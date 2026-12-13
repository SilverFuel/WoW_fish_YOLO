"""Measure how well bites are spotted, away from the game.

Everything here works on pictures that already exist: a simulated scene, a recorded video, a
folder of screenshots, or the pictures in a saved report. Nothing looks at the screen, and nothing
is pressed or clicked. The pictures go through ``Vision``, the same code the app looks with, at the
pace the fishing loop keeps, so what is measured is what the app would have done with them.

What is counted for every cast:

    hit          it spotted the bite, in time and at the bobber
    early        it "spotted" one before the fish bit      (a false alarm, and the real bite is lost)
    wrong place  in time, but not at the bobber            (the same)
    late         only after the bite was over              (the same)
    miss         the fish bit and it spotted nothing
    false alarm  no fish bit, and it "spotted" a bite anyway
    quiet        no fish bit, and it stayed quiet

Precision is the hits out of everything it spotted. Recall is the hits out of every bite there was.
The false-alarm rate is the casts with no fish that set it off anyway, out of all casts with no fish.
A handful of casts proves little, so each comes with the range the true figure probably lies in.
"""
from __future__ import annotations

import collections
import functools
import json
import math
import platform as host
import random
import sys
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from fishbot import __version__
from fishbot.engine import BEFORE_CAST_GAP_SEC, LONGEST_EXTRA_WAIT_SEC, PICTURES_BEFORE_CAST, SETTLE_AFTER_CAST_SEC
from fishbot.settings import SCAN_AREAS, Settings
from fishbot.vision import Vision, scan_region

SCHEMA = 1
METHODS = ('movement', 'look', 'both')

BITE_WINDOW_SEC = 2.0     # a bite spotted later than this after it began is too late to be of use
EARLY_SLACK_SEC = 0.05    # a look that straddles the start of the bite still counts
PLACE_TOLERANCE = 0.05    # how far from the bobber still counts as on it, as a share of the picture's height
EARLY_BITE_SEC = 3.0      # a bite sooner than this after the cast is "early": the movement watcher is not ready yet
NO_BITE_WATCH_SEC = 12.0  # how long a simulated cast with no fish is watched
MIN_POSITIVES_FOR_CALIBRATION = 30
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.bmp', '.webp'}
DEFAULT_THRESHOLDS = (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)


class EvaluationError(Exception):
    """Something about the input is wrong, said in words the person can act on."""


# ----- what really happened, and what was made of it -----

@dataclass(frozen=True)
class Truth:
    """What really happens in one cast. Times are on the recording's own clock, in seconds."""
    cast_at: float
    bite_at: float | None = None    # None: no fish bites on this cast
    bobber: tuple | None = None     # (x, y) of the bobber in the picture, if known
    until: float | None = None      # stop looking at this time


@dataclass
class Seen:
    """What the app's vision made of one cast."""
    spotted_at: float | None = None  # seconds after the cast at which it would have clicked
    position: tuple | None = None    # where
    by: str = ''                     # 'look' or 'movement'
    found_at: float | None = None    # when the movement watcher found the bobber
    bobber: tuple | None = None      # where it found it
    calm_strength: float = 0.0       # the strongest movement of the floating bobber (1.0 would count as a bite)
    spotted_strength: float = 0.0    # the movement at the look that spotted the bite
    best_score: float = 0.0          # the model's highest score in the cast
    held_back: tuple = ()            # reasons a sure sighting was not acted on
    looks: int = 0
    seconds_spent: float = 0.0       # how long the looks took on this computer, all together
    ended: str = 'the time was up'   # or 'spotted', 'the bobber was pulled in'


class SceneClock:
    """The time in the recording. It only moves when the evaluation moves it."""
    now = 0.0
    fetching = 0.0   # how long getting the pictures has taken; that is the recording's time, not the app's

    def __call__(self):
        return self.now


class SourceGrabber:
    """Stands in for the screen: gives the recording's picture at the clock's time."""

    def __init__(self, source, clock):
        self._source, self._clock = source, clock

    def grab(self, region):
        started = time.perf_counter()
        frame = self._source.frame_at(self._clock.now)
        self._clock.fetching += time.perf_counter() - started
        return np.ascontiguousarray(frame[region['top']:region['top'] + region['height'],
                                          region['left']:region['left'] + region['width']])


def whole(frame_size):
    """The region that is the whole picture, for a recording of the game window alone."""
    return {'left': 0, 'top': 0, 'width': int(frame_size[0]), 'height': int(frame_size[1])}


def schedule(cast_at, until, looks_per_second):
    """When the fishing loop looks: a few pictures just before the cast, a pause while the bobber
    flies, then steadily until ``until``. Returns (times before the cast, times after it)."""
    if not looks_per_second > 0:
        raise EvaluationError('The looks per second have to be more than none.')
    before = [cast_at - (PICTURES_BEFORE_CAST - number) * BEFORE_CAST_GAP_SEC for number in range(PICTURES_BEFORE_CAST)]
    looks, number = [], 0
    while cast_at + SETTLE_AFTER_CAST_SEC + number / looks_per_second <= until:
        looks.append(cast_at + SETTLE_AFTER_CAST_SEC + number / looks_per_second)
        number += 1
    return before, looks


def watch_cast(vision, clock, region, truth, before_times, look_times):
    """Show one cast to ``vision`` the way the fishing loop does, and say what it made of it."""
    for moment in before_times:
        clock.now = moment
        vision.before_cast(region)
    clock.now = truth.cast_at
    vision.cast_started()

    seen, held_back, unconfirmed = Seen(), [], 0.0
    for moment in look_times:
        clock.now = moment
        started, fetching = time.perf_counter(), clock.fetching
        position = vision.find_splash(region)
        # The time the look itself took, without the time it took to make or decode the picture.
        seen.seconds_spent += time.perf_counter() - started - (clock.fetching - fetching)
        seen.looks += 1

        since_cast = moment - truth.cast_at
        sighting = vision.last
        seen.best_score = max(seen.best_score, float(sighting.detection.score))
        if sighting.note and sighting.note not in held_back:
            held_back.append(sighting.note)
        movement = sighting.movement
        if movement is not None:
            if movement.bobber is not None and seen.found_at is None:
                # The watcher speaks of the part of the picture it was shown: the middle, if not all of it is scanned.
                height, width = sighting.frame.shape[:2]
                seen.found_at = since_cast
                seen.bobber = (movement.bobber[0] + (region['width'] - width) // 2,
                               movement.bobber[1] + (region['height'] - height) // 2)
            # As with the figure the app shows, a look counts once the next one finds the bobber still
            # there. The jolt of a bobber being pulled in is not the movement of a floating one.
            if movement.phase == 'watching' and movement.still_out:
                seen.calm_strength = max(seen.calm_strength, unconfirmed)
            before_the_bite = truth.bite_at is None or moment < truth.bite_at - EARLY_SLACK_SEC
            unconfirmed = float(movement.strength) if before_the_bite else 0.0

        if position is not None:
            seen.spotted_at, seen.position, seen.by, seen.ended = since_cast, position, sighting.by, 'spotted'
            seen.spotted_strength = float(movement.strength) if movement is not None else 0.0
            break
        if vision.cast_is_over:
            seen.ended = 'the bobber was pulled in'
            break
    seen.held_back = tuple(held_back)
    return seen


def judge(seen, truth, frame_height, bite_window=BITE_WINDOW_SEC, place_tolerance=PLACE_TOLERANCE):
    """Which of the outcomes in this module's description a cast was."""
    if seen.spotted_at is None:
        return 'quiet' if truth.bite_at is None else 'miss'
    if truth.bite_at is None:
        return 'false alarm'
    after_the_bite = truth.cast_at + seen.spotted_at - truth.bite_at
    if after_the_bite < -EARLY_SLACK_SEC:
        return 'early'
    if after_the_bite > bite_window:
        return 'late'
    if truth.bobber is not None and place_error(seen.position, truth.bobber, frame_height) > place_tolerance:
        return 'wrong place'
    return 'hit'


def place_error(position, bobber, frame_height):
    """How far a position is from the bobber, as a share of the picture's height."""
    return max(abs(position[0] - bobber[0]), abs(position[1] - bobber[1])) / frame_height


def cast_record(seen, truth, frame_height, bite_window=BITE_WINDOW_SEC, place_tolerance=PLACE_TOLERANCE):
    """One cast as plain data, for the tables and the JSON file."""
    outcome = judge(seen, truth, frame_height, bite_window, place_tolerance)
    bite_after = None if truth.bite_at is None else truth.bite_at - truth.cast_at
    found = seen.bobber is not None
    return {
        'outcome': outcome,
        'bite_after': None if bite_after is None else round(bite_after, 2),
        'spotted_after': None if seen.spotted_at is None else round(seen.spotted_at, 2),
        'latency': round(seen.spotted_at - bite_after, 3) if outcome == 'hit' else None,
        'by': seen.by,
        'bobber_found_after': None if seen.found_at is None else round(seen.found_at, 2),
        'bobber_off_by': (round(place_error(seen.bobber, truth.bobber, frame_height), 4)
                          if found and truth.bobber is not None else None),
        # Whether what it took for the bobber is the bobber. None: it found nothing, or nobody said where it was.
        'bobber_right': (bool(place_error(seen.bobber, truth.bobber, frame_height) <= place_tolerance)
                         if found and truth.bobber is not None else None),
        'calm_strength': round(seen.calm_strength, 3),
        'spotted_strength': round(seen.spotted_strength, 3),
        'best_score': round(seen.best_score, 4),
        'held_back': list(seen.held_back),
        'looks': seen.looks,
        'ms_per_look': round(seen.seconds_spent / seen.looks * 1000, 1) if seen.looks else None,
        'ended': seen.ended,
    }


# ----- counting -----

def interval(successes, total, z=1.96):
    """The range a true share probably lies in (95%), given ``successes`` out of ``total``. Wilson's method."""
    if total == 0:
        return None
    share = successes / total
    centre = share + z * z / (2 * total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    low, high = (centre - spread) / (1 + z * z / total), (centre + spread) / (1 + z * z / total)
    # At the ends the arithmetic can land a hair past the exact answer.
    return [0.0 if successes == 0 else round(max(0.0, low), 4), 1.0 if successes == total else round(min(1.0, high), 4)]


def _share(successes, total):
    return None if total == 0 else round(successes / total, 4)


def _spread(values):
    """Median, 90th percentile and maximum of a list, or None for an empty one."""
    if not values:
        return None
    ordered = np.sort(np.asarray(values, dtype=np.float64))
    return {'median': round(float(np.median(ordered)), 3), 'p90': round(float(np.percentile(ordered, 90)), 3),
            'max': round(float(ordered[-1]), 3)}


def counts(outcomes):
    """Hits, false alarms, misses and quiet casts from a list of outcomes, with precision and recall."""
    tally = collections.Counter(outcomes)
    hits = tally['hit']
    spoiled = tally['early'] + tally['wrong place'] + tally['late']   # a false alarm that also cost the real bite
    false_alarms, misses = spoiled + tally['false alarm'], spoiled + tally['miss']
    return {
        'tp': hits, 'fp': false_alarms, 'fn': misses, 'tn': tally['quiet'],
        'precision': _share(hits, hits + false_alarms), 'precision_range': interval(hits, hits + false_alarms),
        'recall': _share(hits, hits + misses), 'recall_range': interval(hits, hits + misses),
        'no_fish_casts': tally['false alarm'] + tally['quiet'],
        'false_alarm_rate': _share(tally['false alarm'], tally['false alarm'] + tally['quiet']),
        'false_alarm_rate_range': interval(tally['false alarm'], tally['false alarm'] + tally['quiet']),
        'outcomes': {name: tally[name] for name in ('hit', 'early', 'wrong place', 'late', 'miss', 'false alarm', 'quiet')
                     if tally[name]},
    }


def summarise(name, method, records, group='', keep_casts=False):
    """One line of results from the casts of one scenario or one recording."""
    with_bite = [record for record in records if record['bite_after'] is not None]
    found = [record for record in records if record['bobber_found_after'] is not None and record.get('bobber_right') is not False]
    elsewhere = sum(1 for record in records if record.get('bobber_right') is False)
    off_by = [record['bobber_off_by'] for record in found if record['bobber_off_by'] is not None]
    looks = sum(record['looks'] for record in records)
    row = {
        'name': name, 'group': group, 'method': method,
        'casts': len(records), 'bites': len(with_bite),
        **counts([record['outcome'] for record in records]),
        'latency_sec': _spread([record['latency'] for record in records if record['latency'] is not None]),
        'latencies': [record['latency'] for record in records if record['latency'] is not None],
        'missed_early_bites': sum(1 for record in with_bite
                                  if record['outcome'] == 'miss' and record['bite_after'] < EARLY_BITE_SEC),
        'spotted_by': dict(collections.Counter(record['by'] for record in records if record['outcome'] == 'hit')),
        'false_alarms_by': dict(collections.Counter(record['by'] for record in records
                                                    if record['outcome'] in ('early', 'wrong place', 'late', 'false alarm'))),
        'ms_per_look': round(sum(record['ms_per_look'] * record['looks'] for record in records if record['looks']) / looks, 1)
                       if looks else None,
    }
    if method != 'look':
        row.update({
            'bobber_found': len(found),
            'something_else_taken_for_the_bobber': elsewhere,
            'bobber_found_after_sec': _spread([record['bobber_found_after'] for record in found]),
            'bobber_off_by_max': max(off_by) if off_by else None,
            # How much room there is: floating must stay well under 1.0, a bite must come out well over it.
            'calm_strength_max': max((record['calm_strength'] for record in records), default=None),
            'spotted_strength_min': min((record['spotted_strength'] for record in records
                                         if record['outcome'] == 'hit' and record['by'] == 'movement'), default=None),
        })
    if keep_casts:
        row['cast_details'] = records
    return row


def total(name, rows, method):
    """The rows of one method added up, as a row of its own."""
    chosen = [row for row in rows if row['method'] == method]
    outcomes = collections.Counter()
    for row in chosen:
        outcomes.update(row['outcomes'])
    latencies = [latency for row in chosen for latency in row.get('latencies', [])]
    return {'name': name, 'group': 'total', 'method': method,
            'casts': sum(row['casts'] for row in chosen), 'bites': sum(row['bites'] for row in chosen),
            **counts(list(outcomes.elements())),
            'latency_sec': _spread(latencies), 'latencies': latencies,
            'missed_early_bites': sum(row['missed_early_bites'] for row in chosen)}


# ----- the app's vision, set up for a recording -----

def make_vision(source, clock, method, detector=None, confidence=Settings().confidence, scan_area='full'):
    if method not in METHODS:
        raise EvaluationError(f'"{method}" is not a way of spotting a bite. Choose from: {", ".join(METHODS)}.')
    if method != 'movement' and detector is None:
        raise EvaluationError('Spotting a bite by its look needs the vision model, and none was given.')
    return Vision(detector if method != 'movement' else None, SourceGrabber(source, clock), confidence, scan_area,
                  spot_bites_by=method, clock=clock)


def load_detector(threads=2):
    """The app's own model. Loaded only when a bite is to be spotted by its look."""
    from fishbot.detector import SplashDetector
    return SplashDetector(threads=threads)


# ----- reproducible scenarios -----

def _curve(function):
    table = np.clip(function(np.arange(256, dtype=np.float32) / 255.0) * 255.0, 0, 255).astype(np.uint8)
    return lambda frame: cv2.LUT(frame, table)


def _tinted(blue, green, red):
    tables = [np.clip(np.arange(256, dtype=np.float32) * gain, 0, 255).astype(np.uint8) for gain in (blue, green, red)]
    table = np.stack(tables, axis=1)[:, np.newaxis, :]   # 256 x 1 x 3: one curve per colour
    return lambda frame: cv2.LUT(frame, table)


def _paler(frame, share):
    """Keep ``share`` of the colour; the rest turns grey."""
    grey = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return cv2.addWeighted(frame, share, grey, 1 - share, 0)


def _washed_out(frame):
    return _paler(_curve(lambda value: 0.18 + 0.62 * value ** 0.9)(frame), 0.75)


# What the light, or the screen capture, does to every picture. These are simple curves applied to
# the simulated scene. The three "HDR" ones imitate what a plain screen capture of an HDR desktop
# commonly looks like (grey and flat, too bright, or too dark). They are not real HDR captures.
CAPTURES = {
    '': None,
    'dusk': _tinted(0.62, 0.55, 0.50),
    'night': _curve(lambda value: 0.30 * value ** 1.25),
    'bright noon': _curve(lambda value: 1.35 * value),
    'fog': _curve(lambda value: 0.40 + 0.50 * value),
    'HDR, washed out': _washed_out,
    'HDR, too bright': _curve(lambda value: value ** 0.55),
    'HDR, too dark': _curve(lambda value: value ** 1.9),
}


def _mixed(matrix):
    matrix = np.asarray(matrix, dtype=np.float32)
    return lambda picture: np.clip(picture.astype(np.float32) @ matrix.T, 0, 255).astype(np.uint8)


# Other kinds of water. The scene is recoloured before the bobber is put on it, so the bobber
# keeps its own red and tan. Rows are the new blue, green and red, each mixed from the old ones.
WATERS = {
    '': None,
    'green swamp': _mixed([[0.35, 0.00, 0.00], [0.45, 0.60, 0.00], [0.15, 0.00, 0.90]]),
    'red, like lava': _mixed([[0.00, 0.00, 0.60], [0.00, 0.55, 0.00], [1.00, 0.00, 0.00]]),
    'grey and murky': lambda picture: cv2.convertScaleAbs(_paler(picture, 0.2), alpha=0.85),
}


def _beside(spot):
    """A place for somebody else's bobber, well away from ours."""
    return (spot[0] - 420 if spot[0] > 1100 else spot[0] + 420, spot[1] + 40)


def _another_angler_first(lake, cast_at, spot):
    lake.other_angler = (*_beside(spot), cast_at - 8.0, cast_at + 3.6)      # already fishing; bites while ours floats


def _another_angler_meanwhile(lake, cast_at, spot):
    lake.other_angler = (*_beside(spot), cast_at + 2.6, cast_at + 3.6)      # lands after ours and bites before ours


def _walker(lake, cast_at, spot):
    lake.walker_from = cast_at + 1.5


def _flash(lake, cast_at, spot):
    lake.flash_at = cast_at + 3.9


def _old_bobber(lake, cast_at, spot):
    lake.old_bobber = _beside(spot)     # the last cast's bobber, still floating until this cast is made


def _old_bobber_close(lake, cast_at, spot):
    # Within about a bobber's width of where the new one lands (the bobber is 112 x 84 in the screenshot).
    across = float(lake.random.uniform(40, 110)) * (1 if lake.random.random() < 0.5 else -1)
    lake.old_bobber = (int(spot[0] + across), int(spot[1] + lake.random.uniform(-60, 60)))


def _dips_under(lake, cast_at, spot):
    lake.dips_under = True


def _pulled_in(lake, cast_at, spot):
    lake.pulled_in_at = cast_at + 6.0


def _fades_out(lake, cast_at, spot):
    lake.pulled_in_at, lake.fades_over = cast_at + 6.0, 0.7


# Things that happen during a cast and must not be taken for a bite, or must not hide one.
STORIES = {
    '': None,
    'another angler bites first': _another_angler_first,
    'another angler lands and bites meanwhile': _another_angler_meanwhile,
    'someone walks along the shore': _walker,
    'the whole picture flashes': _flash,
    'the last bobber is still out at the cast': _old_bobber,
    'the last bobber is still out, right beside where the new one lands': _old_bobber_close,
    'the bobber goes right under': _dips_under,
    'the bobber is pulled in at once': _pulled_in,
    'the bobber fades out': _fades_out,
}

NATIVE = (1918, 1080)


@dataclass(frozen=True)
class Scenario:
    """One reproducible situation. Everything that is not named is as in the real screenshot."""
    name: str
    group: str
    size: tuple = NATIVE
    looks_per_second: float = 5.0
    ripple: float = 5.0
    water: str = ''
    capture: str = ''
    story: str = ''
    bite_after: tuple | None = (4.5, 7.5)   # the fish bites this long after the cast (a range), or never
    wide: bool = False                      # the 16:9 scene in the middle of a wider picture, with more water either side
    pretend_game: bool = False              # the app's own pretend game instead of the lake
    full_only: bool = False                 # left out of the quick run


def scenarios():
    """The whole list. Each differs from the baseline in one thing, so its effect can be seen."""
    listed = [
        Scenario('1918 x 1080, calm water, 5 looks a second (the baseline)', 'baseline'),

        Scenario('1280 x 720', 'resolution', size=(1280, 720)),
        Scenario('2560 x 1440', 'resolution', size=(2560, 1440)),
        Scenario('3840 x 2160', 'resolution', size=(3840, 2160)),
        Scenario('3440 x 1440 (21:9, wider than the scene)', 'resolution', size=(3440, 1440), wide=True),
        Scenario('5120 x 1440 (32:9, twice as wide as the scene)', 'resolution', size=(5120, 1440), wide=True),
        Scenario('7680 x 2160 (32:9, two 4K screens wide)', 'resolution', size=(7680, 2160), wide=True, full_only=True),

        Scenario('3.5 looks a second', 'looks per second', looks_per_second=3.5),
        Scenario('10 looks a second', 'looks per second', looks_per_second=10.0),

        Scenario('water three times as rough', 'water', ripple=15.0),
        Scenario('water six times as rough', 'water', ripple=30.0),
        Scenario('green swamp', 'water', water='green swamp'),
        Scenario('red, like lava', 'water', water='red, like lava'),
        Scenario('grey and murky', 'water', water='grey and murky'),

        Scenario('dusk', 'lighting', capture='dusk'),
        Scenario('night', 'lighting', capture='night'),
        Scenario('bright noon', 'lighting', capture='bright noon'),
        Scenario('fog', 'lighting', capture='fog'),

        Scenario('HDR capture, washed out (simulated)', 'SDR and HDR', capture='HDR, washed out'),
        Scenario('HDR capture, too bright (simulated)', 'SDR and HDR', capture='HDR, too bright'),
        Scenario('HDR capture, too dark (simulated)', 'SDR and HDR', capture='HDR, too dark'),

        *(Scenario(story, 'distraction', story=story) for story in list(STORIES)[1:8]),

        Scenario('the bobber floats and no fish comes', 'no bite', bite_after=None),
        Scenario('no fish, and the bobber is pulled in at once', 'no bite', bite_after=None, story='the bobber is pulled in at once'),
        Scenario('no fish, and the bobber fades out', 'no bite', bite_after=None, story='the bobber fades out'),
        Scenario('no fish for us, and another angler gets a bite', 'no bite', bite_after=None, story='another angler bites first'),
        Scenario('no fish, and someone walks along the shore', 'no bite', bite_after=None, story='someone walks along the shore'),
        Scenario('no fish, and the whole picture flashes', 'no bite', bite_after=None, story='the whole picture flashes'),
        Scenario('no fish, rough water (x3)', 'no bite', bite_after=None, ripple=15.0),
        Scenario('no fish, night', 'no bite', bite_after=None, capture='night', full_only=True),
        Scenario('no fish, HDR capture washed out (simulated)', 'no bite', bite_after=None, capture='HDR, washed out',
                 full_only=True),

        *(Scenario(f'the fish bites {seconds} s after the cast', 'early bites', bite_after=(seconds, seconds))
          for seconds in (2.0, 2.5, 3.0, 3.5, 4.0)),

        Scenario('pretend game, a fish bites', 'pretend game', size=(640, 360), bite_after=(3.5, 6.5), pretend_game=True),
        Scenario('pretend game, no fish comes', 'pretend game', size=(640, 360), bite_after=None, pretend_game=True),
    ]
    return listed


@functools.lru_cache(maxsize=3)
def _lake(seed, ripple, water):
    from fishbot.lake import Lake
    return Lake(seed=seed, ripple=ripple, recolour=WATERS[water])


class LakeScene:
    """The simulated lake playing one scenario. The same seed and cast number always give the same pictures."""

    def __init__(self, scenario, seed):
        self.scenario, self.seed = scenario, seed
        self.lake = _lake(seed, scenario.ripple, scenario.water)
        width, height = scenario.size
        self._middle = (round(height * NATIVE[0] / NATIVE[1] / 2) * 2, height) if scenario.wide else (width, height)
        self._side = (width - self._middle[0]) // 2
        self.size = (self._middle[0] + 2 * self._side, height)
        self._capture = CAPTURES[scenario.capture]

    def cast(self, number):
        """Set the scene for cast ``number`` and say what really happens in it."""
        lake, scenario = self.lake, self.scenario
        chance = np.random.default_rng([self.seed, number])
        lake.random = chance    # the landing spot and every drop of spray repeat for the same seed and cast
        lake.size = self._middle
        lake.other_angler = lake.walker_from = lake.flash_at = lake.old_bobber = None
        lake.dips_under, lake.fades_over = False, 0.0

        cast_at = 10.0 + 40.0 * number
        spot = lake.random_spot()
        bite_after = None if scenario.bite_after is None else float(chance.uniform(*scenario.bite_after))
        lake.cast(cast_at, spot=spot, bite_after=bite_after)
        if STORIES[scenario.story] is not None:
            STORIES[scenario.story](lake, cast_at, spot)

        x, y = lake.on_screen(spot)
        return Truth(cast_at, lake.bite_at, bobber=(x + self._side, y),
                     until=cast_at + (NO_BITE_WATCH_SEC if bite_after is None else bite_after + BITE_WINDOW_SEC + 1.0))

    def frame_at(self, moment):
        lake = self.lake
        lake.size = self._middle
        frame = lake.frame(moment)
        if self._side:
            # The same water with nothing on it, mirrored on to each side, rippling out of step with the middle.
            water = lake.water_only(moment, ripples_at=moment + 97.0)
            frame = np.concatenate([water[:, :self._side][:, ::-1], frame, water[:, -self._side:][:, ::-1]], axis=1)
        return frame if self._capture is None else self._capture(frame)


class PretendScene:
    """The app's own pretend game (python bot.py --demo). Its splash is a made-up picture that the
    model answers to, so this shows that the whole chain works, not how well the model sees the game."""

    def __init__(self, scenario, seed):
        from fishbot.platforms import demo
        self.scenario, self.seed = scenario, seed
        self._moment = 0.0
        self.game = demo.DemoGame(bite_after=scenario.bite_after or (1000.0, 1000.0), clock=lambda: self._moment)
        self.size = (demo.REGION['width'], demo.REGION['height'])

    def cast(self, number):
        cast_at = self._moment = 10.0 + 40.0 * number
        # The pretend game rolls its own dice; borrow them for a moment so that the cast repeats.
        dice = random.getstate()
        random.seed(self.seed * 1000 + number)
        try:
            self.game.cast()
        finally:
            random.setstate(dice)
        bites = self.scenario.bite_after is not None
        return Truth(cast_at, self.game.bite_at if bites else None, bobber=self.game.splash_position,
                     until=(self.game.bite_at + BITE_WINDOW_SEC + 1.0) if bites else cast_at + NO_BITE_WATCH_SEC)

    def frame_at(self, moment):
        self._moment = moment
        return self.game.frame()


def run_scenario(scenario, method, seeds, casts_per_seed, detector=None, confidence=Settings().confidence, keep_casts=False):
    """Play one scenario ``casts_per_seed`` times for every seed and count what the app's vision made of it."""
    records = []
    for seed in seeds:
        scene = (PretendScene if scenario.pretend_game else LakeScene)(scenario, seed)
        clock = SceneClock()
        vision = make_vision(scene, clock, method, detector, confidence)
        for number in range(casts_per_seed):
            truth = scene.cast(number)
            before, looks = schedule(truth.cast_at, truth.until, scenario.looks_per_second)
            seen = watch_cast(vision, clock, whole(scene.size), truth, before, looks)
            records.append({'seed': seed, 'cast': number, **cast_record(seen, truth, scene.size[1])})
    return summarise(scenario.name, method, records, scenario.group, keep_casts)


# ----- a recorded video -----

class VideoFrames:
    """The frames of a video file, asked for by time.

    The time of a frame is the time stamp the file gives it, so a recording with an uneven frame
    rate (many screen recorders make those) still gives the right picture. It reads forwards, and
    jumps when asked for a time far ahead or behind.
    """

    def __init__(self, path, crop=None, open_video=cv2.VideoCapture):
        self.path = Path(path)
        if not self.path.is_file():
            raise EvaluationError(f'There is no video at {self.path}.')
        self._video = open_video(str(self.path))
        if not self._video.isOpened():
            raise EvaluationError(f'{self.path.name} could not be opened as a video. MP4, MKV and AVI files normally work.')
        self.frames_per_second = float(self._video.get(cv2.CAP_PROP_FPS) or 0.0)
        if not 1.0 <= self.frames_per_second <= 1000.0:
            raise EvaluationError(f'{self.path.name} does not say how many frames a second it has, so its times cannot be told.')
        self.frame_count = int(self._video.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.length = self.frame_count / self.frames_per_second
        width, height = int(self._video.get(cv2.CAP_PROP_FRAME_WIDTH)), int(self._video.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.crop = crop or (0, 0, width, height)
        left, top, crop_width, crop_height = self.crop
        if not (0 <= left < left + crop_width <= width and 0 <= top < top + crop_height <= height):
            raise EvaluationError(f'The part to cut out ({left}, {top}, {crop_width} x {crop_height}) does not fit '
                                  f'in the video, which is {width} x {height}.')
        self.size = (crop_width, crop_height)
        self.longest_gap = 0.0    # the longest time between two frames in a row, of those read

        # Does the file stamp its frames with their times? Most do. If not, a steady frame rate is assumed.
        self._index, self._zero, self._stamped = -1, 0.0, False
        stamps = []
        for _ in range(2):
            if self._video.read()[0]:
                stamps.append(self._video.get(cv2.CAP_PROP_POS_MSEC) / 1000.0)
        if len(stamps) == 2 and 0.0 < stamps[1] - stamps[0] < 60.0:
            self._zero, self._stamped = stamps[0], True
        self._frame = self._at = self._ahead = self._ahead_at = None

    def _next(self):
        """The next frame in the file and the time it is shown from, or (None, None) at the end."""
        read, frame = self._video.read()
        if not read:
            return None, None
        self._index += 1
        at = self._video.get(cv2.CAP_PROP_POS_MSEC) / 1000.0 - self._zero if self._stamped else self._index / self.frames_per_second
        left, top, width, height = self.crop
        return frame[top:top + height, left:left + width], at

    def _jump(self, moment):
        """Start reading again from a little before ``moment``. Where exactly it landed is told by the time stamps."""
        guess = max(0, int((moment - 1.0) * self.frames_per_second))
        for attempt in range(5):
            start = guess if attempt < 4 else 0
            self._video.set(cv2.CAP_PROP_POS_FRAMES, start)
            self._index = start - 1
            self._frame, self._at = self._next()
            if self._frame is None and start > 0:
                guess = start // 2          # past the end of the file
                continue
            if self._frame is None or start == 0 or self._at <= moment + 0.001:
                break
            # It landed after the moment: the frames are not evenly spaced. Aim earlier, in proportion.
            guess = int(start * max(0.0, moment - 1.0) / self._at)
        if self._frame is None:
            raise EvaluationError(f'{self.path.name} has no frame at {moment:.2f} s.')
        self._ahead, self._ahead_at = self._next()

    def frame_at(self, moment):
        """The frame that was showing at ``moment`` seconds from the start."""
        if self._at is None or moment < self._at - 0.001 or moment > self._at + 2.0:
            self._jump(moment)
        # A frame is on screen from its own time until the next frame's. The last one stays.
        while self._ahead is not None and self._ahead_at <= moment + 0.001:
            self.longest_gap = max(self.longest_gap, self._ahead_at - self._at)
            self._frame, self._at = self._ahead, self._ahead_at
            self._ahead, self._ahead_at = self._next()
        return self._frame

    def close(self):
        self._video.release()


def read_cast_labels(path, length=None, offset=(0, 0)):
    """The casts written down for a video: a JSON file like

        {"casts": [{"cast_at": 12.4, "bite_at": 21.9, "bobber": [1010, 640]},
                   {"cast_at": 30.1, "bite_at": null}]}

    Times are seconds from the start of the video. ``bite_at`` is null when no fish bit. ``bobber``
    (where the bobber floats, in the video's own pixels) and ``until`` (stop looking) may be left out.
    """
    try:
        written = json.loads(Path(path).read_text(encoding='utf-8'))
    except OSError as error:
        raise EvaluationError(f'The labels file {path} could not be read ({error.strerror or error}).') from None
    except ValueError as error:
        raise EvaluationError(f'The labels file {path} is not valid JSON ({error}).') from None
    casts = written.get('casts') if isinstance(written, dict) else None
    if not isinstance(casts, list) or not casts:
        raise EvaluationError(f'The labels file {path} needs a list called "casts" with at least one cast in it.')

    def number(cast, name, place, needed=False):
        value = cast.get(name)
        if value is None and not needed:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EvaluationError(f'{place}: "{name}" must be a number of seconds.')
        return float(value)

    truths = []
    for position, cast in enumerate(casts, start=1):
        place = f'Cast {position} in {Path(path).name}'
        if not isinstance(cast, dict):
            raise EvaluationError(f'{place} must be written as {{"cast_at": ..., "bite_at": ...}}.')
        cast_at = number(cast, 'cast_at', place, needed=True)
        bite_at, until = number(cast, 'bite_at', place), number(cast, 'until', place)
        if bite_at is not None and bite_at <= cast_at:
            raise EvaluationError(f'{place}: the bite ({bite_at} s) has to come after the cast ({cast_at} s).')
        if truths and cast_at <= truths[-1].cast_at:
            raise EvaluationError(f'{place}: the casts have to be in the order they happened.')
        if length is not None and max(cast_at, bite_at or 0.0) > length:
            raise EvaluationError(f'{place} is at {max(cast_at, bite_at or 0.0)} s, and the video is only {length:.1f} s long.')
        bobber = cast.get('bobber')
        if bobber is not None:
            if (not isinstance(bobber, list) or len(bobber) != 2
                    or any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in bobber)):
                raise EvaluationError(f'{place}: "bobber" must be two numbers, [x, y].')
            bobber = (bobber[0] - offset[0], bobber[1] - offset[1])
        truths.append(Truth(cast_at, bite_at, bobber, until))
    return truths


def _with_ends(truths, length, cast_seconds, bite_window):
    """Fill in when to stop looking at each cast: as the app would, and never into the next cast."""
    filled = []
    for position, truth in enumerate(truths):
        until = truth.until
        if until is None:
            until = (truth.bite_at + bite_window + 1.0 if truth.bite_at is not None
                     else truth.cast_at + cast_seconds + LONGEST_EXTRA_WAIT_SEC)
        if position + 1 < len(truths):
            # The pictures before the next cast are that cast's own.
            until = min(until, truths[position + 1].cast_at - (PICTURES_BEFORE_CAST + 1) * BEFORE_CAST_GAP_SEC)
        filled.append(Truth(truth.cast_at, truth.bite_at, truth.bobber, min(until, length)))
    return filled


def evaluate_recording(source, truths, method, name, detector=None, looks_per_second=Settings().checks_per_second,
                       confidence=Settings().confidence, scan_area='full', bite_window=BITE_WINDOW_SEC,
                       place_tolerance=PLACE_TOLERANCE, cast_seconds=Settings().cast_seconds, length=None):
    """Show the labelled casts of one recording to the app's vision. ``source`` has ``frame_at`` and ``size``."""
    clock = SceneClock()
    vision = make_vision(source, clock, method, detector, confidence, scan_area)
    records = []
    for number, truth in enumerate(_with_ends(truths, length if length is not None else math.inf, cast_seconds, bite_window), 1):
        before, looks = schedule(truth.cast_at, truth.until, looks_per_second)
        before = [max(0.0, moment) for moment in before]
        seen = watch_cast(vision, clock, whole(source.size), truth, before, looks)
        records.append({'cast': number, 'cast_at': truth.cast_at,
                        **cast_record(seen, truth, source.size[1], bite_window, place_tolerance)})
    return summarise(name, method, records, 'video', keep_casts=True)


# ----- the pictures in a saved report -----

class ReportCast:
    """One cast from a saved report: its pictures and the times they were taken at, from the cast."""

    def __init__(self, name, looks, pictures):
        self.name, self.looks = name, looks
        self._pictures = pictures
        self._times = [look['seconds'] for look in looks]
        self.size = (pictures[0].shape[1], pictures[0].shape[0])
        self.before = [moment for moment in self._times if moment < 0]
        self.after = [moment for moment in self._times if moment >= 0]

    def frame_at(self, moment):
        nearest = min(range(len(self._times)), key=lambda index: abs(self._times[index] - moment))
        return self._pictures[nearest]

    @property
    def then(self):
        """What the app made of this cast when it happened: (seconds, 'look' or 'movement'), or None."""
        for look in self.looks:
            if look.get('sure_enough'):
                return look['seconds'], look.get('spotted_by') or 'look'
        return None


def read_report(path):
    """The casts in a report saved from the page, as ``ReportCast`` objects."""
    try:
        archive = zipfile.ZipFile(path)
    except OSError as error:
        raise EvaluationError(f'The report {path} could not be opened ({error.strerror or error}).') from None
    except zipfile.BadZipFile:
        raise EvaluationError(f'{path} is not a report: it is not a ZIP file.') from None

    with archive:
        names = archive.namelist()
        folders = sorted({name.split('/')[1] for name in names if name.startswith('casts/') and name.count('/') == 2})
        casts = []
        for folder in folders:
            pictures = sorted(name for name in names if name.startswith(f'casts/{folder}/') and name.lower().endswith('.jpg'))
            if not pictures:
                continue
            try:
                looks = json.loads(archive.read(f'casts/{folder}/looks.json'))
            except (KeyError, ValueError):
                looks = None
            if not isinstance(looks, list) or len(looks) != len(pictures):
                raise EvaluationError(f'The report is damaged: in {folder}, looks.json does not match the {len(pictures)} pictures.')
            decoded = [cv2.imdecode(np.frombuffer(archive.read(name), dtype=np.uint8), cv2.IMREAD_COLOR) for name in pictures]
            kept = [(look, picture) for look, picture in zip(looks, decoded) if picture is not None]
            if kept:
                casts.append(ReportCast(folder, [look for look, _ in kept], [picture for _, picture in kept]))
    if not casts:
        if folders:
            raise EvaluationError('This report was saved without its pictures, so there is nothing to look at again. '
                                  'Save a report with the pictures included, and use that.')
        raise EvaluationError('This report holds no pictures of casts: none had been made when it was saved, or it was saved '
                              'without them. Fish for a cast or two, then save a report with the pictures included.')
    return casts


def evaluate_report(casts, method, detector=None, confidence=Settings().confidence, bites=None,
                    bite_window=BITE_WINDOW_SEC):
    """Look at a report's casts again. ``bites`` says what really happened where the person knows:
    {cast name or number: seconds after the cast the fish bit, or None for no fish}."""
    bites = {_cast_number(name): value for name, value in (bites or {}).items()}
    held = sorted(_cast_number(cast.name) for cast in casts)
    for number in bites:
        if number not in held:
            raise EvaluationError(f'The report has no cast {number}. It holds: {", ".join(str(cast) for cast in held)}.')
    lines, records = [], []
    for cast in casts:
        clock = SceneClock()
        vision = make_vision(cast, clock, method, detector, confidence)
        labelled = _cast_number(cast.name) in bites
        bite_after = bites.get(_cast_number(cast.name))
        truth = Truth(0.0, bite_after if labelled else None)
        seen = watch_cast(vision, clock, whole(cast.size), truth, cast.before, cast.after)
        record = {'cast': cast.name, **cast_record(seen, truth, cast.size[1], bite_window)}
        if labelled:
            records.append(record)
        else:
            record['outcome'] = 'not labelled'
        lines.append({**record, 'then': cast.then, 'pictures': len(cast.looks)})
    return lines, (summarise('the labelled casts in the report', method, records, 'report') if records else None)


def _cast_number(name):
    digits = ''.join(character for character in str(name) if character.isdigit())
    if not digits:
        raise EvaluationError(f'"{name}" is not a cast number.')
    return int(digits)


# ----- labelled screenshots -----

@dataclass(frozen=True)
class Labelled:
    """A screenshot and where the bite splashes in it are: boxes as (x1, y1, x2, y2). No boxes means no splash.

    ``shares`` says the boxes are shares of the picture (0 to 1) rather than pixels.
    """
    path: Path
    boxes: tuple = ()
    shares: bool = False


def _yolo_boxes(path):
    """Boxes from a YOLO label file: "class cx cy w h" per line, as shares of the picture. A line with
    more numbers is an outline (x y x y ...), and the box around it is used."""
    boxes = []
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        parts = line.split()
        if not parts:
            continue
        try:
            values = [float(part) for part in parts[1:]]
        except ValueError:
            raise EvaluationError(f'{path}, line {number}: expected numbers, as in "0 0.51 0.62 0.06 0.08".') from None
        if len(values) == 4:
            centre_x, centre_y, width, height = values
            box = (centre_x - width / 2, centre_y - height / 2, centre_x + width / 2, centre_y + height / 2)
        elif len(values) >= 6 and len(values) % 2 == 0:
            box = (min(values[0::2]), min(values[1::2]), max(values[0::2]), max(values[1::2]))
        else:
            raise EvaluationError(f'{path}, line {number}: expected "class cx cy w h".')
        if not all(-0.01 <= value <= 1.01 for value in box):
            raise EvaluationError(f'{path}, line {number}: the numbers must be shares of the picture, between 0 and 1.')
        boxes.append(box)
    return tuple(boxes)


def find_labelled(folder, labels_file=None, no_bites=False):
    """The screenshots under ``folder`` with their labels. Returns (list of Labelled, notes for the person).

    Three ways to label, tried in this order:
      - ``labels_file``: a JSON file, {"images": {"shot1.png": [[x1, y1, x2, y2]], "shot2.png": []}}, boxes in pixels;
      - ``no_bites``: every picture shows no bite (to count false alarms on ordinary play);
      - a YOLO data set: for images/shot1.png the boxes are in labels/shot1.txt (or shot1.txt beside the picture).
        A picture with no label file, or an empty one, shows no bite.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise EvaluationError(f'There is no folder at {folder}.')
    pictures = sorted(path for path in folder.rglob('*') if path.suffix.lower() in IMAGE_SUFFIXES and path.is_file())
    if not pictures:
        raise EvaluationError(f'No pictures (PNG, JPG, BMP, WEBP) were found under {folder}.')

    if labels_file is not None:
        try:
            written = json.loads(Path(labels_file).read_text(encoding='utf-8'))
        except OSError as error:
            raise EvaluationError(f'The labels file {labels_file} could not be read ({error.strerror or error}).') from None
        except ValueError as error:
            raise EvaluationError(f'The labels file {labels_file} is not valid JSON ({error}).') from None
        images = written.get('images') if isinstance(written, dict) else None
        if not isinstance(images, dict) or not images:
            raise EvaluationError(f'The labels file {labels_file} needs {{"images": {{"name.png": [[x1, y1, x2, y2]], ...}}}}.')
        by_name = {path.relative_to(folder).as_posix(): path for path in pictures}
        items = []
        for name, boxes in images.items():
            if name not in by_name:
                raise EvaluationError(f'The labels file names {name}, which is not under {folder}.')
            if not isinstance(boxes, list) or any(not isinstance(box, list) or len(box) != 4 for box in boxes):
                raise EvaluationError(f'The boxes for {name} must be a list of [x1, y1, x2, y2].')
            items.append(Labelled(by_name[name], tuple(tuple(float(value) for value in box) for box in boxes)))
        skipped = len(pictures) - len(items)
        return items, ([f'{skipped} picture(s) under {folder} are not in the labels file and were left out.'] if skipped else [])

    if no_bites:
        return [Labelled(path) for path in pictures], ['Every picture was taken to show no bite, as asked.']

    items, with_file = [], 0
    for path in pictures:
        candidates = [path.with_suffix('.txt')]
        parts = list(path.parts)
        if 'images' in parts[:-1]:
            position = len(parts) - 1 - parts[:-1][::-1].index('images') - 1
            candidates.insert(0, Path(*parts[:position], 'labels', *parts[position + 1:]).with_suffix('.txt'))
        label = next((candidate for candidate in candidates if candidate.is_file()), None)
        with_file += label is not None
        items.append(Labelled(path, _yolo_boxes(label) if label is not None else (), shares=True))
    if with_file == 0:
        raise EvaluationError(f'No labels were found for the pictures under {folder}. Give a labels file, put YOLO label '
                              'files in a "labels" folder beside "images", or say that none of the pictures shows a bite.')
    without = len(pictures) - with_file
    return items, ([f'{without} picture(s) have no label file and were taken to show no bite.'] if without else [])


def read_picture(path):
    """A picture file as BGR pixels, or None if it cannot be read. Unlike OpenCV's own reader, this
    also opens files whose folder has accents or other non-English letters in its name on Windows."""
    try:
        return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        return None


class _PictureScreen:
    """Stands in for the screen with one still picture at a time."""

    def __init__(self):
        self.picture, self._cut = None, {}

    def show(self, picture):
        self.picture, self._cut = picture, {}

    def grab(self, region):
        key = (region['left'], region['top'], region['width'], region['height'])
        if key not in self._cut:   # the same array every time, so the model is only run on it once
            self._cut[key] = np.ascontiguousarray(self.picture[key[1]:key[1] + key[3], key[0]:key[0] + key[2]])
        return self._cut[key]


class _OncePerPicture:
    """Runs the model once on each picture, and answers for every threshold from that one run.

    ``detect_all`` gives the surest candidate first, then the other distinct ones that reach the
    threshold. Those are the first few of the ones that reach any lower threshold, so one run at
    the lowest threshold holds the answer for all the others.
    """

    def __init__(self, detector, lowest):
        self._detector, self._lowest = detector, lowest
        self._frame, self._size, self._candidates = None, None, None
        self.seconds = []

    def detect_all(self, frame, size, minimum):
        if frame is not self._frame or size != self._size:
            started = time.perf_counter()
            self._candidates = self._detector.detect_all(frame, size, self._lowest)
            self.seconds.append(time.perf_counter() - started)
            self._frame, self._size = frame, size
        return [self._candidates[0], *(candidate for candidate in self._candidates[1:] if candidate.score >= minimum)]

    @property
    def surest(self):
        return self._candidates[0]


def _inside(point, box, slack=0.1):
    """Whether a point is in a box, allowing for a label drawn a little tight."""
    grow_x, grow_y = (box[2] - box[0]) * slack, (box[3] - box[1]) * slack
    return box[0] - grow_x <= point[0] <= box[2] + grow_x and box[1] - grow_y <= point[1] <= box[3] + grow_y


def calibration(scores, right, bins=10):
    """How well a score matches how often it is right.

    The scores are put in ``bins`` equal steps. For each step: how many there are, their mean, and
    the share that was right. If the scores meant what they say, the last two would match. ``gap``
    is how far apart they are on average, weighted by how many are in each step (0 is perfect).
    """
    steps, gap, counted = [], 0.0, len(scores)
    for step in range(bins):
        low, high = step / bins, (step + 1) / bins
        chosen = [index for index, score in enumerate(scores) if low <= score < high or (step == bins - 1 and score >= high)]
        if not chosen:
            continue
        mean = sum(scores[index] for index in chosen) / len(chosen)
        share = sum(1 for index in chosen if right[index]) / len(chosen)
        gap += len(chosen) / counted * abs(mean - share)
        steps.append({'from': low, 'to': high, 'pictures': len(chosen), 'mean_score': round(mean, 4), 'share_right': round(share, 4)})
    positives = sum(1 for value in right if value)
    return {'steps': steps, 'gap': round(gap, 4) if counted else None, 'pictures': counted, 'right': positives,
            'enough_to_mean_something': positives >= MIN_POSITIVES_FOR_CALIBRATION}


def evaluate_images(items, detector, thresholds=DEFAULT_THRESHOLDS, scan_area='full'):
    """Run the app's look at every labelled screenshot, once, and count the outcome at every threshold.

    At a threshold, a picture with a splash is a hit if the app would click inside a labelled box.
    A click anywhere else is a false alarm (and the splash, if there was one, a miss).
    Returns (one row per threshold, the calibration table, per-picture details, pictures that could not be
    read, how long the model took per picture in milliseconds).
    """
    thresholds = sorted(set(float(value) for value in thresholds))
    screen, once = _PictureScreen(), _OncePerPicture(detector, min(thresholds))
    lookers = {threshold: Vision(once, screen, threshold, scan_area, spot_bites_by='look') for threshold in thresholds}
    outcomes = {threshold: [] for threshold in thresholds}
    held_back = {threshold: collections.Counter() for threshold in thresholds}
    scores, right, details, unreadable = [], [], [], []

    for item in items:
        picture = read_picture(item.path)
        if picture is None:
            unreadable.append(str(item.path))
            continue
        height, width = picture.shape[:2]
        boxes = [(box[0] * width, box[1] * height, box[2] * width, box[3] * height) if item.shares else box for box in item.boxes]
        region = whole((width, height))
        screen.show(picture)

        detail = {'picture': str(item.path), 'size': [width, height], 'splashes': len(boxes), 'clicked_at': {}}
        for threshold in thresholds:
            position = lookers[threshold].find_splash(region)
            note = lookers[threshold].last.note
            if note:
                held_back[threshold][note] += 1
            on_a_splash = position is not None and any(_inside(position, box) for box in boxes)
            if position is None:
                outcome = 'miss' if boxes else 'quiet'
            elif not boxes:
                outcome = 'false alarm'
            else:
                outcome = 'hit' if on_a_splash else 'wrong place'
            outcomes[threshold].append(outcome)
            if position is not None:
                detail['clicked_at'][f'{threshold:.2f}'] = [int(position[0]), int(position[1])]

        # For the calibration: the surest thing in the picture, whatever it scores, and whether it is a splash.
        surest = once.surest
        scan = scan_region(region, SCAN_AREAS[scan_area][0])
        centre = (scan['left'] + surest.center[0], scan['top'] + surest.center[1])
        scores.append(float(surest.score))
        right.append(any(_inside(centre, box) for box in boxes))
        detail.update(surest_score=round(float(surest.score), 4), surest_is_a_splash=right[-1])
        details.append(detail)

    rows = []
    for threshold in thresholds:
        tally = counts(outcomes[threshold])
        negatives = sum(1 for detail in details if detail['splashes'] == 0)
        rows.append({'name': f'threshold {threshold:.2f}', 'group': 'images', 'method': 'look', 'threshold': threshold,
                     'pictures': len(details), 'with_a_splash': len(details) - negatives, 'without': negatives, **tally,
                     'false_alarms_on_pictures_without': tally['outcomes'].get('false alarm', 0),
                     'held_back': dict(held_back[threshold])})
    speed = _spread([seconds * 1000 for seconds in once.seconds])
    return rows, calibration(scores, right), details, unreadable, speed


# ----- a made-up labelled set, to try the tools on -----

def make_synthetic_set(folder, count=40, seed=1):
    """Write a small YOLO-style data set made from the pretend game and the simulated lake.

    Half the pictures show the pretend game's made-up splash (labelled), the rest show no bite:
    the pretend game's floating bobber, and the simulated lake with its bobber floating. None of
    it is a picture of a real bite. It is for trying the tools and their formats, nothing more.
    """
    from fishbot.lake import Lake
    from fishbot.platforms import demo

    folder = Path(folder)
    (folder / 'images').mkdir(parents=True, exist_ok=True)
    (folder / 'labels').mkdir(parents=True, exist_ok=True)
    moment = [0.0]
    game = demo.DemoGame(bite_after=(4.0, 4.0), clock=lambda: moment[0])
    lake = Lake(seed=seed, size=(1280, 720))
    width, height, half = demo.REGION['width'], demo.REGION['height'], demo.SPLASH_HALF
    dice = random.getstate()
    random.seed(seed)
    try:
        for number in range(count):
            name, boxes = f'{number:03d}', []
            if number % 2 == 0:
                moment[0] = number * 100.0
                game.cast()
                moment[0] += 4.5                    # the fish is on
                picture = game.frame()
                x, y = game.splash_position
                boxes = [(x / width, y / height, 2 * half / width, 2 * half / height)]
            elif number % 4 == 1:
                moment[0] = number * 100.0
                game.cast()
                moment[0] += 2.5                    # floating, nothing yet
                picture = game.frame()
            else:
                lake.cast(number * 100.0, spot=lake.random_spot(), bite_after=None)
                picture = lake.frame(number * 100.0 + 3.0)
            (folder / 'images' / f'{name}.png').write_bytes(cv2.imencode('.png', picture)[1].tobytes())
            (folder / 'labels' / f'{name}.txt').write_text(
                ''.join(f'0 {x:.6f} {y:.6f} {w:.6f} {h:.6f}\n' for x, y, w, h in boxes), encoding='utf-8')
    finally:
        random.setstate(dice)
    return count


def make_synthetic_video(path, seed=1, size=(960, 540), frames_per_second=20,
                         casts=((3.0, 6.3), (15.0, None), (29.0, 5.5)), length=38.0):
    """Write a short video of the simulated lake, and beside it the labels file that goes with it.

    ``casts`` is (when the cast is made, how long after it the fish bites or None) for each cast.
    After a bite the bobber is taken in, as it is when the fish is looted; with no fish it is pulled
    in after ten seconds. It is a made-up scene, for trying the tools and their formats, nothing more.
    Returns the path of the labels file.
    """
    from fishbot.lake import Lake

    path = Path(path)
    if path.suffix.lower() != '.avi':
        raise EvaluationError('The made-up video is written as an AVI file: give a name that ends in .avi.')
    lake = Lake(seed=seed, size=size)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), frames_per_second, size)
    if not writer.isOpened():
        raise EvaluationError(f'A video could not be written to {path}.')
    waiting, labels = list(casts), []
    try:
        for index in range(int(length * frames_per_second)):
            now = index / frames_per_second
            if waiting and now >= waiting[0][0]:
                cast_at, bite_after = waiting.pop(0)
                lake.random = np.random.default_rng([seed, len(labels)])
                spot = lake.random_spot()
                lake.cast(cast_at, spot=spot, bite_after=bite_after)
                lake.pulled_in_at = cast_at + (10.0 if bite_after is None else bite_after + 1.5)
                x, y = lake.on_screen(spot)
                labels.append({'cast_at': cast_at, 'bite_at': lake.bite_at, 'bobber': [round(x), round(y)]})
            writer.write(lake.frame(now))
    finally:
        writer.release()
    labels_path = path.with_suffix('.json')
    labels_path.write_text(json.dumps({'casts': labels}, indent=1) + '\n', encoding='utf-8')
    return labels_path


# ----- keeping and comparing results -----

def environment():
    """Where the numbers were made, so two files can be told apart."""
    try:
        import onnxruntime
        runtime = onnxruntime.__version__
    except Exception as error:  # the movement watcher needs no model, so its results stand without one
        runtime = f'not available ({type(error).__name__})'
    import os
    return {'python': sys.version.split()[0], 'system': host.platform(), 'processors': os.cpu_count(),
            'numpy': np.__version__, 'opencv': cv2.__version__, 'onnxruntime': runtime}


def results(command, settings, rows, notes=(), **more):
    """Everything from one run, ready to be written as JSON."""
    return {'kind': 'wow-fish-yolo evaluation', 'schema': SCHEMA, 'app_version': __version__, 'command': command,
            'made_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'settings': settings, 'environment': environment(),
            'notes': list(notes), 'rows': rows, **more}


def write_results(path, data):
    Path(path).write_text(json.dumps(data, indent=1) + '\n', encoding='utf-8')


def read_results(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except OSError as error:
        raise EvaluationError(f'{path} could not be read ({error.strerror or error}).') from None
    except ValueError:
        raise EvaluationError(f'{path} is not a results file: it is not valid JSON.') from None
    if not isinstance(data, dict) or data.get('kind') != 'wow-fish-yolo evaluation' or not isinstance(data.get('rows'), list):
        raise EvaluationError(f'{path} is not a results file from this tool.')
    if data.get('schema') != SCHEMA:
        raise EvaluationError(f'{path} was written in format {data.get("schema")}, and this version reads format {SCHEMA}.')
    return data


def _ranges_apart(first, second):
    return first is not None and second is not None and (first[1] < second[0] or second[1] < first[0])


def compare(before, after):
    """Line up two results by scenario and method. For each pair: the two rows and whether the change
    in recall or precision is more than chance alone would explain."""
    key = lambda row: (row['name'], row['method'])   # noqa: E731
    first, second = {key(row): row for row in before['rows']}, {key(row): row for row in after['rows']}
    pairs = []
    for name in first:
        if name not in second:
            continue
        old, new = first[name], second[name]
        beyond_chance = [measure for measure in ('recall', 'precision')
                         if _ranges_apart(old.get(f'{measure}_range'), new.get(f'{measure}_range'))]
        pairs.append({'name': name[0], 'method': name[1], 'before': old, 'after': new, 'beyond_chance': beyond_chance})
    return {'pairs': pairs,
            'only_before': [list(name) for name in first if name not in second],
            'only_after': [list(name) for name in second if name not in first]}


# ----- words and tables -----

def percent(share, span=None):
    if share is None:
        return '-'
    text = f'{share * 100:.0f}%'
    return text if span is None else f'{text} ({span[0] * 100:.0f}-{span[1] * 100:.0f})'


def table(headings, lines):
    """Plain columns: the first is left-aligned text, the rest are right-aligned."""
    lines = [[str(cell) for cell in line] for line in lines]
    widths = [max(len(heading), *(len(line[column]) for line in lines)) if lines else len(heading)
              for column, heading in enumerate(headings)]
    def put(cells):   # noqa: E306
        return '  '.join(cell.ljust(width) if column == 0 else cell.rjust(width)
                         for column, (cell, width) in enumerate(zip(cells, widths))).rstrip()
    return '\n'.join([put(headings), put(['-' * width for width in widths]), *(put(line) for line in lines)])


def cast_table(rows):
    """The table for scenarios and recordings: one line per row of results."""
    def number(value, form='{:.2f}'):
        return '-' if value is None else form.format(value)

    lines = []
    for row in rows:
        latency = row.get('latency_sec') or {}
        found = '-'
        if 'bobber_found' in row:
            wrong = row.get('something_else_taken_for_the_bobber')
            found = f'{row["bobber_found"]}/{row["casts"]}' + (f' ({wrong} wrong)' if wrong else '')
        lines.append([row['name'], row['method'], row['casts'], row['bites'], row['tp'], row['fp'], row['fn'],
                      percent(row['precision'], row['precision_range']), percent(row['recall'], row['recall_range']),
                      percent(row['false_alarm_rate'], row['false_alarm_rate_range']),
                      number(latency.get('median')), number(latency.get('p90')), number(latency.get('max')),
                      found, number(row.get('calm_strength_max')), number(row.get('spotted_strength_min'), '{:.1f}')])
    return table(['what', 'by', 'casts', 'bites', 'hit', 'false', 'missed', 'precision (range)', 'recall (range)',
                  'false alarms, no fish', 'late: median', 'p90', 'max s', 'bobber found', 'calm max', 'bite min'], lines)
