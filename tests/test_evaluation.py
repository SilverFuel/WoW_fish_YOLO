"""The offline evaluation: counting, the scenarios, videos, saved reports, labelled screenshots and the command line.

Every picture here is made in the test: the simulated lake, the app's pretend game, or plain
arrays. Nothing looks at the screen and nothing is pressed. Where the real detector is run, it is
to check that the measuring is right, not to claim how well it sees the game.
"""
import importlib.util
import json
import re
import subprocess
import sys
import zipfile

import cv2
import numpy as np
import pytest

from fishbot import engine, evaluation, lake, vision
from fishbot.detector import Detection
from fishbot.evaluation import EvaluationError, Seen, Truth
from fishbot.motion import Movement
from fishbot.platforms import demo
from tests.conftest import ROOT


def load_tool():
    spec = importlib.util.spec_from_file_location('evaluate_tool', ROOT / 'tools' / 'evaluate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def tool():
    return load_tool()


@pytest.fixture(scope='module')
def splash_detector():
    return evaluation.load_detector(threads=2)


def named(text):
    return next(scenario for scenario in evaluation.scenarios() if text in scenario.name)


# ----- judging one cast -----

@pytest.mark.parametrize('spotted_at, position, bite_at, expected', [
    (None, None, None, 'quiet'),
    (None, None, 106.0, 'miss'),
    (4.0, (500, 500), None, 'false alarm'),
    (6.1, (500, 500), 106.0, 'hit'),
    (5.97, (500, 500), 106.0, 'hit'),            # the look that straddles the start of the bite
    (5.0, (500, 500), 106.0, 'early'),
    (8.5, (500, 500), 106.0, 'late'),
    (6.1, (500, 600), 106.0, 'wrong place'),     # 100 of 1000 pixels away: more than the 5% allowed
    (6.1, (540, 500), 106.0, 'hit'),             # 4% away
])
def test_a_cast_is_judged_by_when_and_where_the_bite_was_spotted(spotted_at, position, bite_at, expected):
    truth = Truth(cast_at=100.0, bite_at=bite_at, bobber=(500, 500))
    assert evaluation.judge(Seen(spotted_at=spotted_at, position=position), truth, frame_height=1000) == expected


def test_the_place_is_not_checked_when_nobody_wrote_down_where_the_bobber_was():
    truth = Truth(cast_at=100.0, bite_at=106.0)
    assert evaluation.judge(Seen(spotted_at=6.2, position=(5, 5)), truth, frame_height=1000) == 'hit'


def test_a_wider_window_for_the_bite_can_be_asked_for():
    truth, seen = Truth(cast_at=0.0, bite_at=5.0), Seen(spotted_at=8.0, position=(1, 1))
    assert evaluation.judge(seen, truth, 100) == 'late'
    assert evaluation.judge(seen, truth, 100, bite_window=4.0) == 'hit'


def test_one_cast_as_plain_data():
    truth = Truth(cast_at=100.0, bite_at=106.0, bobber=(500, 500))
    seen = Seen(spotted_at=6.25, position=(505, 498), by='movement', found_at=2.0, bobber=(510, 500),
                calm_strength=0.31, spotted_strength=2.4, looks=27, seconds_spent=0.135, ended='spotted')
    record = evaluation.cast_record(seen, truth, frame_height=1000)
    assert record['outcome'] == 'hit' and record['by'] == 'movement'
    assert record['bite_after'] == 6.0 and record['spotted_after'] == 6.25 and record['latency'] == 0.25
    assert record['bobber_found_after'] == 2.0 and record['bobber_off_by'] == 0.01 and record['bobber_right'] is True
    assert record['ms_per_look'] == 5.0
    json.dumps(record)   # it has to go into a file as it is

    missed = evaluation.cast_record(Seen(looks=40), truth, frame_height=1000)
    assert missed['outcome'] == 'miss' and missed['latency'] is None and missed['bobber_off_by'] is None
    assert missed['bobber_right'] is None

    # It "found the bobber" a quarter of the picture away: that is something else, and it is said so.
    astray = evaluation.cast_record(Seen(found_at=2.0, bobber=(500, 750), looks=40), truth, frame_height=1000)
    assert astray['bobber_off_by'] == 0.25 and astray['bobber_right'] is False


# ----- counting -----

def test_a_spoiled_bite_counts_as_a_false_alarm_and_as_a_miss():
    tally = evaluation.counts(['hit', 'hit', 'hit', 'early', 'wrong place', 'late', 'miss', 'false alarm', 'quiet', 'quiet'])
    assert (tally['tp'], tally['fp'], tally['fn'], tally['tn']) == (3, 4, 4, 2)
    assert tally['precision'] == round(3 / 7, 4) and tally['recall'] == round(3 / 7, 4)
    # Of the three casts with no fish, one set it off. Three casts leave that share wide open.
    assert tally['no_fish_casts'] == 3 and tally['false_alarm_rate'] == round(1 / 3, 4)
    assert tally['false_alarm_rate_range'] == evaluation.interval(1, 3) == [0.0615, 0.7923]
    assert tally['outcomes'] == {'hit': 3, 'early': 1, 'wrong place': 1, 'late': 1, 'miss': 1, 'false alarm': 1, 'quiet': 2}


def test_with_nothing_to_count_there_is_no_precision_or_recall():
    tally = evaluation.counts(['quiet', 'quiet'])
    assert tally['precision'] is None and tally['recall'] is None
    assert tally['precision_range'] is None and tally['recall_range'] is None
    # Two quiet casts are no proof that it never raises a false alarm: the range says how little they show.
    assert tally['false_alarm_rate'] == 0.0 and tally['false_alarm_rate_range'] == [0.0, 0.6576]
    assert evaluation.counts(['hit'])['false_alarm_rate'] is None


@pytest.mark.parametrize('successes, total, expected', [
    (0, 0, None),
    (4, 4, [0.5101, 1.0]),
    (0, 4, [0.0, 0.4899]),
    (50, 100, [0.4038, 0.5962]),
    (9, 10, [0.5958, 0.9821]),
])
def test_the_range_is_wilsons(successes, total, expected):
    assert evaluation.interval(successes, total) == expected


def test_more_casts_give_a_narrower_range():
    few, many = evaluation.interval(9, 10), evaluation.interval(900, 1000)
    assert many[1] - many[0] < (few[1] - few[0]) / 5


def record(outcome, bite_after=6.0, latency=None, by='', found=2.0, calm=0.3, strength=0.0, looks=30, right=True):
    return {'outcome': outcome, 'bite_after': bite_after, 'spotted_after': None, 'latency': latency, 'by': by,
            'bobber_found_after': found, 'bobber_off_by': None if found is None else (0.01 if right else 0.25),
            'bobber_right': None if found is None else right, 'calm_strength': calm,
            'spotted_strength': strength, 'best_score': 0.0, 'held_back': [], 'looks': looks, 'ms_per_look': 5.0,
            'ended': 'spotted' if outcome == 'hit' else 'the time was up'}


def test_a_scenario_is_summed_up_in_one_row():
    records = [record('hit', latency=0.1, by='movement', strength=1.8), record('hit', latency=0.3, by='movement', strength=2.6),
               record('hit', latency=0.2, by='look'), record('miss', bite_after=2.0, found=None, calm=0.0),
               record('miss', bite_after=6.0, right=False), record('false alarm', bite_after=None, by='movement'),
               record('quiet', bite_after=None, calm=0.45)]
    row = evaluation.summarise('a scenario', 'both', records, group='a group')

    assert (row['casts'], row['bites'], row['tp'], row['fp'], row['fn'], row['tn']) == (7, 5, 3, 1, 2, 1)
    assert row['latency_sec'] == {'median': 0.2, 'p90': 0.28, 'max': 0.3}
    assert row['missed_early_bites'] == 1        # the one that bit sooner than the watcher is ready for
    assert row['spotted_by'] == {'movement': 2, 'look': 1} and row['false_alarms_by'] == {'movement': 1}
    assert row['bobber_found'] == 5 and row['something_else_taken_for_the_bobber'] == 1 and row['bobber_off_by_max'] == 0.01
    assert row['no_fish_casts'] == 2 and row['false_alarm_rate'] == 0.5
    assert '5/7 (1 wrong)' in evaluation.cast_table([row]) and '50% (9-91)' in evaluation.cast_table([row])
    assert row['calm_strength_max'] == 0.45 and row['spotted_strength_min'] == 1.8
    assert 'cast_details' not in row
    assert 'bobber_found' not in evaluation.summarise('by look', 'look', records)
    assert evaluation.summarise('kept', 'both', records, keep_casts=True)['cast_details'] == records


def test_rows_add_up_to_a_total_for_each_method():
    first = evaluation.summarise('one', 'movement', [record('hit', latency=0.1), record('miss')])
    second = evaluation.summarise('two', 'movement', [record('hit', latency=0.5), record('quiet', bite_after=None)])
    other = evaluation.summarise('one', 'look', [record('false alarm', bite_after=None)])
    total = evaluation.total('everything', [first, second, other], 'movement')

    assert (total['casts'], total['bites'], total['tp'], total['fp'], total['fn'], total['tn']) == (4, 3, 2, 0, 1, 1)
    assert total['latency_sec'] == {'median': 0.3, 'p90': 0.46, 'max': 0.5}
    assert total['recall'] == round(2 / 3, 4) and total['precision'] == 1.0


# ----- the pace of the looks -----

def test_the_looks_keep_the_fishing_loops_pace():
    before, looks = evaluation.schedule(cast_at=100.0, until=103.0, looks_per_second=5)

    assert len(before) == engine.PICTURES_BEFORE_CAST
    assert before == pytest.approx([100.0 - (engine.PICTURES_BEFORE_CAST - number) * engine.BEFORE_CAST_GAP_SEC
                                    for number in range(engine.PICTURES_BEFORE_CAST)])
    assert looks[0] == pytest.approx(100.0 + engine.SETTLE_AFTER_CAST_SEC)
    assert np.diff(looks) == pytest.approx(0.2)
    assert looks[-1] <= 103.0 < looks[-1] + 0.2 + 1e-9


class ScriptedVision:
    """Stands in for the app's vision: answers each look as its script says."""

    def __init__(self, script):
        self._script = iter(script)
        self.calls, self.last = [], None

    def before_cast(self, region):
        self.calls.append('before')

    def cast_started(self):
        self.calls.append('cast')

    def find_splash(self, region):
        self.calls.append('look')
        position, score, movement, by, note = next(self._script)
        # It was shown the middle 80 x 60 of a 100 x 100 window, as when only part of the game is scanned.
        self.last = vision.Sighting(np.zeros((60, 80, 3), dtype=np.uint8), Detection(score, 0, 0, 10, 10), position is not None,
                                    note=note, movement=movement, by=by)
        return position

    @property
    def cast_is_over(self):
        return self.last.movement is not None and self.last.movement.phase == 'gone'


def floating(strength, still_out=True, phase='watching'):
    return Movement(phase, (50.0, 60.0), (40, 50, 60, 70), strength, False, still_out)


def test_a_cast_is_shown_the_way_the_fishing_loop_does_it_and_stops_at_the_first_sighting():
    looking = Movement('looking', None, None, 0.0, False, False)
    script = [(None, 0.02, looking, '', ''), (None, 0.03, floating(0.0), '', ''), (None, 0.61, floating(0.2), '', 'the wrong size'),
              (None, 0.05, floating(0.4), '', ''), ((52, 61), 0.07, floating(1.9), 'movement', ''), (None, 0.0, floating(0.0), '', '')]
    seen_by = ScriptedVision(script)
    clock, truth = evaluation.SceneClock(), Truth(cast_at=10.0, bite_at=11.75)
    before, looks = evaluation.schedule(10.0, 14.0, 5)

    seen = evaluation.watch_cast(seen_by, clock, evaluation.whole((100, 100)), truth, before, looks)

    assert seen_by.calls == ['before'] * 3 + ['cast'] + ['look'] * 5       # nothing after the sighting
    assert seen.spotted_at == pytest.approx(1.8) and seen.position == (52, 61) and seen.by == 'movement'
    assert seen.ended == 'spotted' and seen.looks == 5
    assert seen.found_at == pytest.approx(1.2)
    assert seen.bobber == (60.0, 80.0)       # (50, 60) in the part it was shown is (60, 80) in the window
    assert seen.best_score == pytest.approx(0.61) and seen.held_back == ('the wrong size',)
    assert seen.calm_strength == pytest.approx(0.4) and seen.spotted_strength == pytest.approx(1.9)
    assert clock.now == pytest.approx(11.8)


def test_the_jolt_of_a_bobber_being_pulled_in_is_not_counted_as_floating_movement():
    script = [(None, 0.0, floating(0.0), '', ''), (None, 0.0, floating(0.3), '', ''),
              (None, 0.0, floating(3.2, still_out=False), '', ''),          # it is being pulled in
              (None, 0.0, floating(0.0, still_out=False, phase='gone'), '', ''), (None, 0.0, floating(9.0), '', '')]
    seen_by = ScriptedVision(script)
    before, looks = evaluation.schedule(0.0, 9.0, 5)

    seen = evaluation.watch_cast(seen_by, evaluation.SceneClock(), evaluation.whole((100, 100)), Truth(0.0), before, looks)

    assert seen.ended == 'the bobber was pulled in' and seen.looks == 4 and seen.spotted_at is None
    assert seen.calm_strength == pytest.approx(0.0)      # 0.3 was the last look before it left; 3.2 was the leaving


def test_the_stand_in_screen_gives_the_recordings_picture_at_the_clocks_time():
    class Numbered:
        def frame_at(self, moment):
            return np.full((40, 60, 3), int(moment), dtype=np.uint8)

    clock = evaluation.SceneClock()
    grabber = evaluation.SourceGrabber(Numbered(), clock)
    clock.now = 7.0
    cut = grabber.grab({'left': 10, 'top': 5, 'width': 20, 'height': 8})

    assert cut.shape == (8, 20, 3) and int(cut[0, 0, 0]) == 7 and cut.flags['C_CONTIGUOUS']
    assert clock.fetching >= 0.0


def test_a_method_has_to_be_one_the_app_has_and_a_look_needs_the_model():
    clock = evaluation.SceneClock()
    with pytest.raises(EvaluationError, match='not a way of spotting'):
        evaluation.make_vision(None, clock, 'magic')
    with pytest.raises(EvaluationError, match='needs the vision model'):
        evaluation.make_vision(None, clock, 'both')
    assert evaluation.make_vision(None, clock, 'movement') is not None


# ----- the scenarios -----

def test_the_list_of_scenarios_is_sound():
    listed = evaluation.scenarios()
    names = [scenario.name for scenario in listed]

    assert len(set(names)) == len(names)
    assert {scenario.group for scenario in listed} == {
        'baseline', 'resolution', 'looks per second', 'water', 'lighting', 'SDR and HDR', 'distraction', 'no bite',
        'early bites', 'pretend game'}
    for scenario in listed:
        assert scenario.water in evaluation.WATERS and scenario.capture in evaluation.CAPTURES
        assert scenario.story in evaluation.STORIES
    assert any(scenario.full_only for scenario in listed)
    assert sum(1 for scenario in listed if scenario.bite_after is None) >= 5      # false alarms need casts with no fish
    # Every made-up capture of an HDR screen says that it is made up.
    assert all('simulated' in scenario.name for scenario in listed if scenario.capture.startswith('HDR'))


def test_light_and_capture_change_the_picture_and_nothing_else():
    picture = np.random.default_rng(1).integers(40, 200, (30, 40, 3), dtype=np.uint8)
    for name, change in evaluation.CAPTURES.items():
        if change is None:
            continue
        changed = change(picture.copy())
        assert changed.shape == picture.shape and changed.dtype == np.uint8, name
        assert not np.array_equal(changed, picture), name
    assert evaluation.CAPTURES['night'](picture).mean() < picture.mean() * 0.4
    assert evaluation.CAPTURES['HDR, too dark'](picture).mean() < picture.mean() < evaluation.CAPTURES['HDR, too bright'](picture).mean()
    washed = evaluation.CAPTURES['HDR, washed out'](picture).astype(np.float32)
    assert washed.std() < picture.astype(np.float32).std() * 0.75

    for name, change in evaluation.WATERS.items():
        if change is not None:
            changed = change(picture.copy())
            assert changed.shape == picture.shape and changed.dtype == np.uint8 and not np.array_equal(changed, picture), name


def test_a_scenario_gives_the_same_result_every_time():
    scenario = named('baseline')
    first = evaluation.run_scenario(scenario, 'movement', [3], 1, keep_casts=True)
    second = evaluation.run_scenario(scenario, 'movement', [3], 1, keep_casts=True)

    def without_timing(row):
        casts = [{name: value for name, value in cast.items() if name != 'ms_per_look'} for cast in row['cast_details']]
        return {**{name: value for name, value in row.items() if name not in ('ms_per_look', 'cast_details')}, 'casts_seen': casts}

    assert without_timing(first) == without_timing(second)
    assert first['casts'] == 1 and first['group'] == 'baseline' and first['method'] == 'movement'
    cast = first['cast_details'][0]
    assert cast['seed'] == 3 and cast['cast'] == 0
    # The plain cast on calm water is the one the bobber watcher was built on (tests/test_motion.py).
    assert cast['outcome'] == 'hit' and cast['by'] == 'movement' and cast['bobber_off_by'] < 0.03


def test_a_cast_with_no_fish_is_counted_as_quiet_not_as_a_miss():
    row = evaluation.run_scenario(named('the bobber floats and no fish comes'), 'movement', [1], 1, keep_casts=True)

    assert (row['bites'], row['tp'], row['fp'], row['fn'], row['tn']) == (0, 0, 0, 0, 1)
    assert row['recall'] is None and row['precision'] is None
    assert row['cast_details'][0]['looks'] == len(evaluation.schedule(0.0, evaluation.NO_BITE_WATCH_SEC, 5)[1])


def test_a_wide_scene_is_the_asked_size_with_the_bobber_in_its_middle_part():
    scenario = named('3440 x 1440')
    scene = evaluation.LakeScene(scenario, seed=1)
    truth = scene.cast(0)
    picture = scene.frame_at(truth.cast_at + 3.0)

    assert scene.size == (3440, 1440) and picture.shape == (1440, 3440, 3)
    assert 441 < truth.bobber[0] < 3440 - 441
    # The bobber is where the truth says: that spot differs from the same spot before the cast.
    x, y = int(truth.bobber[0]), int(truth.bobber[1])
    empty = scene.frame_at(truth.cast_at - 0.2)
    assert np.abs(picture[y - 20:y + 20, x - 20:x + 20].astype(int) - empty[y - 20:y + 20, x - 20:x + 20]).mean() > 10


def test_each_cast_of_a_scene_is_its_own_and_repeats():
    scene = evaluation.LakeScene(named('baseline'), seed=2)
    first, second = scene.cast(0), scene.cast(1)
    again = evaluation.LakeScene(named('baseline'), seed=2).cast(1)

    assert first.bobber != second.bobber and second.cast_at > first.until
    assert again == second


def test_the_pretend_game_goes_through_the_real_model(splash_detector):
    row = evaluation.run_scenario(named('pretend game, a fish bites'), 'both', [1], 1, detector=splash_detector, keep_casts=True)
    cast = row['cast_details'][0]

    assert (row['tp'], row['fp'], row['fn']) == (1, 0, 0)
    assert cast['outcome'] == 'hit' and cast['best_score'] >= 0.8 and 0 <= cast['latency'] <= 0.4


def test_the_pretend_game_repeats_without_disturbing_other_dice():
    import random
    random.seed(5)
    expected = random.random()
    random.seed(5)
    scene = evaluation.PretendScene(named('pretend game, a fish bites'), seed=4)
    first = scene.cast(0)
    assert random.random() == expected

    assert evaluation.PretendScene(named('pretend game, a fish bites'), seed=4).cast(0) == first
    assert evaluation.PretendScene(named('pretend game, no fish comes'), seed=4).cast(0).bite_at is None


# ----- a recorded video -----

def numbered_video(path, frames=50, frames_per_second=10, size=(64, 48)):
    """A video whose every frame says which one it is: its number in binary, as six black or white stripes."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), frames_per_second, size)
    assert writer.isOpened()
    for number in range(frames):
        frame = np.zeros((size[1], size[0], 3), dtype=np.uint8)
        for bit in range(6):
            if number >> bit & 1:
                frame[:, 2 + bit * 10:10 + bit * 10] = 255
        writer.write(frame)
    writer.release()
    return path


def number_of(frame):
    return sum(1 << bit for bit in range(6) if frame[:, 4 + bit * 10:8 + bit * 10].mean() > 127)


def test_a_video_gives_the_frame_that_was_showing_at_a_time(tmp_path):
    video = evaluation.VideoFrames(numbered_video(tmp_path / 'numbered.avi'))

    assert video.size == (64, 48) and video.frames_per_second == pytest.approx(10.0)
    assert video.length == pytest.approx(5.0)
    assert number_of(video.frame_at(0.0)) == 0
    assert number_of(video.frame_at(0.25)) == 2          # frame 2 is on screen from 0.2 s to 0.3 s
    assert number_of(video.frame_at(0.3)) == 3
    assert number_of(video.frame_at(0.3)) == 3           # asking again does not move on
    assert number_of(video.frame_at(1.2)) == 12          # reading forwards
    assert number_of(video.frame_at(4.4)) == 44          # a jump ahead
    assert number_of(video.frame_at(0.7)) == 7           # and back
    assert number_of(video.frame_at(99.0)) == 49         # past the end: the last frame stays
    assert number_of(video.frame_at(2.0)) == 20          # and it can still go back from there
    assert video.longest_gap == pytest.approx(0.1)
    video.close()


class UnevenVideo:
    """Stands in for OpenCV's reader with a recording whose frames are not evenly spaced, as many
    screen recorders make them. It claims 10 frames a second; frame number n is really shown from STAMPS[n]."""
    STAMPS = [0.0, 0.1, 0.2, 0.9, 1.0, 1.1, 1.2, 3.0, 3.1, 3.2, 3.3, 3.4, 5.0, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7]

    def __init__(self, path, stamped=True):
        self._next, self._stamp, self._stamped, self.seeks = 0, 0.0, stamped, []

    def isOpened(self):
        return True

    def get(self, what):
        return {cv2.CAP_PROP_FPS: 10.0, cv2.CAP_PROP_FRAME_COUNT: 57, cv2.CAP_PROP_FRAME_WIDTH: 8, cv2.CAP_PROP_FRAME_HEIGHT: 6,
                cv2.CAP_PROP_POS_MSEC: self._stamp * 1000.0 if self._stamped else 0.0}[what]

    def set(self, what, value):
        assert what == cv2.CAP_PROP_POS_FRAMES
        self.seeks.append(int(value))
        self._next = int(value)

    def read(self):
        if self._next >= len(self.STAMPS):
            return False, None
        self._stamp = self.STAMPS[self._next]
        self._next += 1
        return True, np.full((6, 8, 3), self._next - 1, dtype=np.uint8)

    def release(self):
        pass


def test_an_uneven_recording_is_read_by_its_own_time_stamps(tmp_path):
    (tmp_path / 'uneven.mp4').write_bytes(b'stands in for a recording')
    video = evaluation.VideoFrames(tmp_path / 'uneven.mp4', open_video=UnevenVideo)

    def showing_at(moment):
        return int(video.frame_at(moment)[0, 0, 0])

    assert showing_at(0.0) == 0 and showing_at(0.25) == 2
    assert showing_at(0.6) == 2                  # nothing new came for 0.7 s: frame 2 was still on screen
    assert showing_at(0.9) == 3 and showing_at(1.25) == 6 and showing_at(2.9) == 6
    assert showing_at(5.45) == 16                # a jump ahead, to where a steady frame rate would have put frame 54
    assert showing_at(3.05) == 7                 # and back
    assert showing_at(60.0) == 19                # past the end: the last frame stays
    assert video.longest_gap == pytest.approx(1.8)


def test_a_recording_without_time_stamps_is_taken_to_have_a_steady_frame_rate(tmp_path):
    (tmp_path / 'plain.avi').write_bytes(b'stands in for a recording')
    video = evaluation.VideoFrames(tmp_path / 'plain.avi', open_video=lambda path: UnevenVideo(path, stamped=False))

    assert [int(video.frame_at(moment)[0, 0, 0]) for moment in (0.0, 0.35, 1.2, 0.5, 1.9)] == [0, 3, 12, 5, 19]


def test_a_part_of_the_video_can_be_cut_out(tmp_path):
    writer = cv2.VideoWriter(str(tmp_path / 'halves.avi'), cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 48))
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[:, 32:] = 200
    for _ in range(5):
        writer.write(frame)
    writer.release()

    right = evaluation.VideoFrames(tmp_path / 'halves.avi', crop=(40, 8, 20, 30))
    assert right.size == (20, 30) and right.frame_at(0.2).shape == (30, 20, 3) and right.frame_at(0.2).mean() > 180

    with pytest.raises(EvaluationError, match='does not fit'):
        evaluation.VideoFrames(tmp_path / 'halves.avi', crop=(40, 8, 30, 30))


def test_a_video_that_is_not_there_or_not_a_video_is_said_plainly(tmp_path):
    with pytest.raises(EvaluationError, match='There is no video'):
        evaluation.VideoFrames(tmp_path / 'missing.mp4')
    (tmp_path / 'notes.mp4').write_text('not a video', encoding='utf-8')
    with pytest.raises(EvaluationError, match='could not be opened as a video'):
        evaluation.VideoFrames(tmp_path / 'notes.mp4')


def write_labels(tmp_path, content):
    path = tmp_path / 'labels.json'
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')
    return path


def test_the_casts_written_down_for_a_video_are_read(tmp_path):
    path = write_labels(tmp_path, {'casts': [{'cast_at': 12.4, 'bite_at': 21.9, 'bobber': [1010, 640]},
                                             {'cast_at': 30, 'bite_at': None, 'until': 41.5},
                                             {'cast_at': 50.5}]})
    truths = evaluation.read_cast_labels(path, length=60.0, offset=(10, 40))

    assert truths == [Truth(12.4, 21.9, (1000, 600), None), Truth(30.0, None, None, 41.5), Truth(50.5, None, None, None)]


@pytest.mark.parametrize('content, message', [
    ('{not json', 'not valid JSON'),
    ({'cast': []}, 'needs a list called "casts"'),
    ({'casts': []}, 'needs a list called "casts"'),
    ({'casts': ['12.4']}, 'must be written as'),
    ({'casts': [{'bite_at': 3}]}, '"cast_at" must be a number'),
    ({'casts': [{'cast_at': '12'}]}, '"cast_at" must be a number'),
    ({'casts': [{'cast_at': 12, 'bite_at': 11}]}, 'has to come after the cast'),
    ({'casts': [{'cast_at': 12}, {'cast_at': 5}]}, 'in the order they happened'),
    ({'casts': [{'cast_at': 12, 'bite_at': 75}]}, 'only 60.0 s long'),
    ({'casts': [{'cast_at': 12, 'bobber': [1, 2, 3]}]}, '"bobber" must be two numbers'),
    ({'casts': [{'cast_at': 12, 'bobber': 'left'}]}, '"bobber" must be two numbers'),
])
def test_a_mistake_in_the_labels_is_said_with_the_cast_it_is_in(tmp_path, content, message):
    with pytest.raises(EvaluationError, match=message):
        evaluation.read_cast_labels(write_labels(tmp_path, content), length=60.0)


def test_a_missing_labels_file_is_said_plainly(tmp_path):
    with pytest.raises(EvaluationError, match='could not be read'):
        evaluation.read_cast_labels(tmp_path / 'nowhere.json')


def test_a_cast_is_watched_as_long_as_the_app_would_and_never_into_the_next_one():
    truths = [Truth(10.0, 16.0), Truth(20.0, None), Truth(30.0, None), Truth(70.0, None, None, 75.0), Truth(90.0, 97.0)]
    ends = [truth.until for truth in evaluation._with_ends(truths, length=98.5, cast_seconds=20, bite_window=2.0)]
    before_next = (engine.PICTURES_BEFORE_CAST + 1) * engine.BEFORE_CAST_GAP_SEC

    assert ends[0] == pytest.approx(19.0)                       # the bite, the time allowed to spot it, and a second
    assert ends[1] == pytest.approx(30.0 - before_next)         # the next cast's pictures are its own
    assert ends[2] == pytest.approx(30.0 + 20 + engine.LONGEST_EXTRA_WAIT_SEC)
    assert ends[3] == pytest.approx(75.0)                       # as written down
    assert ends[4] == pytest.approx(98.5)                       # the video ends first


def test_a_made_up_video_is_written_with_its_labels_and_measured(tmp_path):
    labels = evaluation.make_synthetic_video(tmp_path / 'lake.avi', seed=2, size=(640, 360), frames_per_second=10,
                                             casts=((1.0, 5.2), (10.0, None)), length=16.0)
    written = json.loads(labels.read_text(encoding='utf-8'))
    assert labels == tmp_path / 'lake.json' and [cast['cast_at'] for cast in written['casts']] == [1.0, 10.0]
    assert written['casts'][0]['bite_at'] == pytest.approx(6.2) and written['casts'][1]['bite_at'] is None

    frames = evaluation.VideoFrames(tmp_path / 'lake.avi')
    truths = evaluation.read_cast_labels(labels, frames.length)
    row = evaluation.evaluate_recording(frames, truths, 'movement', 'lake.avi', length=frames.length)
    frames.close()

    assert frames.size == (640, 360) and frames.length == pytest.approx(16.0)
    assert [cast['outcome'] for cast in row['cast_details']] == ['hit', 'quiet']
    assert (row['tp'], row['fp'], row['fn'], row['tn']) == (1, 0, 0, 1) and row['group'] == 'video'
    assert 0 <= row['cast_details'][0]['latency'] <= 0.5 and row['cast_details'][0]['bobber_off_by'] < 0.03
    assert row['cast_details'][1]['bobber_found_after'] is not None and row['cast_details'][1]['ended'] == 'the time was up'


def test_the_made_up_video_has_to_be_an_avi(tmp_path):
    with pytest.raises(EvaluationError, match='ends in .avi'):
        evaluation.make_synthetic_video(tmp_path / 'lake.mp4')


# ----- a saved report -----

def jpeg(picture):
    encoded, data = cv2.imencode('.jpg', picture, [cv2.IMWRITE_JPEG_QUALITY, 78])
    assert encoded
    return data.tobytes()


def pretend_report(path, with_pictures=True, bite_after=4.0):
    """A report as the page saves it, holding one cast of the pretend game. Returns when the fish bit."""
    moment = [0.0]
    game = demo.DemoGame(bite_after=(bite_after, bite_after), clock=lambda: moment[0])
    before, looks = evaluation.schedule(100.0, 100.0 + bite_after + 0.6, 5)
    moment[0] = 100.0
    game.cast()
    entries, pictures = [], []
    for number, when in enumerate([*before, *looks]):
        moment[0] = when
        seconds = (number - len(before)) * engine.BEFORE_CAST_GAP_SEC if number < len(before) else when - 100.0
        last = number == len(before) + len(looks) - 1
        entries.append({'seconds': round(seconds, 2), 'score': 0.9 if last else 0.03, 'sure_enough': last,
                        'held_back_because': '', 'spotted_by': 'look' if last else '', 'seen_size': [640, 360]})
        pictures.append(jpeg(cv2.resize(game.frame(), (512, 288), interpolation=cv2.INTER_AREA)))
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('report.txt', 'WoW Fish YOLO report\n')
        archive.writestr('casts/cast-0007/looks.json', json.dumps(entries))
        if with_pictures:
            for number, (entry, picture) in enumerate(zip(entries, pictures)):
                name = f'{number:03d}-at-{entry["seconds"]:05.2f}s-{round(entry["score"] * 100):02d}pct.jpg'
                archive.writestr(f'casts/cast-0007/{name}', picture)
    return bite_after


def test_the_casts_in_a_saved_report_are_read_with_their_times(tmp_path):
    pretend_report(tmp_path / 'report.zip')
    casts = evaluation.read_report(tmp_path / 'report.zip')

    assert [cast.name for cast in casts] == ['cast-0007'] and casts[0].size == (512, 288)
    assert casts[0].before == [-0.45, -0.3, -0.15] and casts[0].after[0] == 1.0 and casts[0].after[1] == 1.2
    assert casts[0].then == (casts[0].after[-1], 'look')
    assert casts[0].frame_at(-0.3).shape == (288, 512, 3)


def test_a_report_is_looked_at_again_and_counted_where_the_truth_is_given(tmp_path):
    bite_after = pretend_report(tmp_path / 'report.zip')
    casts = evaluation.read_report(tmp_path / 'report.zip')

    lines, summary = evaluation.evaluate_report(casts, 'movement')
    assert summary is None and lines[0]['outcome'] == 'not labelled'
    assert lines[0]['spotted_after'] is not None and lines[0]['by'] == 'movement' and lines[0]['pictures'] == len(casts[0].looks)

    lines, summary = evaluation.evaluate_report(casts, 'movement', bites={'7': bite_after})
    assert lines[0]['outcome'] == 'hit' and (summary['tp'], summary['fp'], summary['fn']) == (1, 0, 0)

    lines, summary = evaluation.evaluate_report(casts, 'movement', bites={'cast-0007': None})
    assert lines[0]['outcome'] == 'false alarm' and summary['fp'] == 1    # said to have had no fish: then it is one

    with pytest.raises(EvaluationError, match='not a cast number'):
        evaluation.evaluate_report(casts, 'movement', bites={'the last one': 3.0})
    with pytest.raises(EvaluationError, match='The report has no cast 3. It holds: 7.'):
        evaluation.evaluate_report(casts, 'movement', bites={'3': 3.0})


def test_a_report_without_pictures_says_so(tmp_path):
    pretend_report(tmp_path / 'bare.zip', with_pictures=False)
    with pytest.raises(EvaluationError, match='saved without its pictures'):
        evaluation.read_report(tmp_path / 'bare.zip')

    with zipfile.ZipFile(tmp_path / 'empty.zip', 'w') as archive:
        archive.writestr('report.txt', 'WoW Fish YOLO report\n')
    with pytest.raises(EvaluationError, match='holds no pictures of casts'):
        evaluation.read_report(tmp_path / 'empty.zip')

    (tmp_path / 'notes.zip').write_text('not a zip', encoding='utf-8')
    with pytest.raises(EvaluationError, match='not a ZIP file'):
        evaluation.read_report(tmp_path / 'notes.zip')
    with pytest.raises(EvaluationError, match='could not be opened'):
        evaluation.read_report(tmp_path / 'nowhere.zip')


def test_a_damaged_report_is_said_to_be_damaged(tmp_path):
    with zipfile.ZipFile(tmp_path / 'damaged.zip', 'w') as archive:
        archive.writestr('casts/cast-0001/looks.json', json.dumps([{'seconds': 1.0}, {'seconds': 1.2}]))
        archive.writestr('casts/cast-0001/000-at-01.00s-03pct.jpg', jpeg(np.zeros((20, 30, 3), dtype=np.uint8)))
    with pytest.raises(EvaluationError, match='damaged'):
        evaluation.read_report(tmp_path / 'damaged.zip')


# ----- labelled screenshots -----

def test_yolo_labels_are_boxes_and_outlines(tmp_path):
    label = tmp_path / 'shot.txt'
    label.write_text('0 0.5 0.6 0.1 0.2\n\n1 0.1 0.2 0.3 0.2 0.3 0.5 0.1 0.4\n', encoding='utf-8')

    boxes = evaluation._yolo_boxes(label)
    assert boxes[0] == pytest.approx((0.45, 0.5, 0.55, 0.7))
    assert boxes[1] == pytest.approx((0.1, 0.2, 0.3, 0.5))      # the box around the outline


@pytest.mark.parametrize('line, message', [
    ('0 0.5 0.6 wide 0.2', 'expected numbers'),
    ('0 0.5 0.6 0.1', 'expected "class cx cy w h"'),
    ('0 500 600 100 200', 'between 0 and 1'),
])
def test_a_mistake_in_a_yolo_label_names_the_file_and_line(tmp_path, line, message):
    label = tmp_path / 'shot.txt'
    label.write_text(f'0 0.5 0.5 0.1 0.1\n{line}\n', encoding='utf-8')
    with pytest.raises(EvaluationError, match=f'line 2: .*{re.escape(message)}'):
        evaluation._yolo_boxes(label)


def picture_file(path, value=90):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cv2.imencode(path.suffix, np.full((36, 64, 3), value, dtype=np.uint8))[1].tobytes())
    return path


def test_a_yolo_data_set_is_found_with_its_labels(tmp_path):
    picture_file(tmp_path / 'images' / 'val' / 'bite.png')
    picture_file(tmp_path / 'images' / 'val' / 'calm.jpg')
    picture_file(tmp_path / 'images' / 'val' / 'empty-label.png')
    picture_file(tmp_path / 'loose' / 'beside.png')
    (tmp_path / 'labels' / 'val').mkdir(parents=True)
    (tmp_path / 'labels' / 'val' / 'bite.txt').write_text('0 0.5 0.5 0.2 0.2\n', encoding='utf-8')
    (tmp_path / 'labels' / 'val' / 'empty-label.txt').write_text('', encoding='utf-8')
    (tmp_path / 'loose' / 'beside.txt').write_text('0 0.25 0.25 0.1 0.1\n', encoding='utf-8')

    items, notes = evaluation.find_labelled(tmp_path)
    boxes = {item.path.name: item.boxes for item in items}

    assert set(boxes) == {'bite.png', 'calm.jpg', 'empty-label.png', 'beside.png'}
    assert boxes['bite.png'] == (pytest.approx((0.4, 0.4, 0.6, 0.6)),) and boxes['beside.png'] != ()
    assert boxes['calm.jpg'] == () and boxes['empty-label.png'] == ()
    assert all(item.shares for item in items)
    assert notes == ['1 picture(s) have no label file and were taken to show no bite.']


def test_screenshots_can_be_labelled_in_one_file_or_all_said_to_show_no_bite(tmp_path):
    picture_file(tmp_path / 'shots' / 'one.png')
    picture_file(tmp_path / 'shots' / 'two.png')
    picture_file(tmp_path / 'shots' / 'three.png')
    labels = tmp_path / 'labels.json'
    labels.write_text(json.dumps({'images': {'one.png': [[10, 12, 30, 28]], 'two.png': []}}), encoding='utf-8')

    items, notes = evaluation.find_labelled(tmp_path / 'shots', labels_file=labels)
    assert [(item.path.name, item.boxes, item.shares) for item in items] == [
        ('one.png', ((10.0, 12.0, 30.0, 28.0),), False), ('two.png', (), False)]
    assert notes == ['1 picture(s) under ' + str(tmp_path / 'shots') + ' are not in the labels file and were left out.']

    items, notes = evaluation.find_labelled(tmp_path / 'shots', no_bites=True)
    assert len(items) == 3 and all(item.boxes == () for item in items) and 'no bite' in notes[0]


def test_screenshots_without_any_labels_are_not_guessed_at(tmp_path):
    with pytest.raises(EvaluationError, match='There is no folder'):
        evaluation.find_labelled(tmp_path / 'nowhere')
    (tmp_path / 'shots').mkdir()
    with pytest.raises(EvaluationError, match='No pictures'):
        evaluation.find_labelled(tmp_path / 'shots')
    picture_file(tmp_path / 'shots' / 'one.png')
    with pytest.raises(EvaluationError, match='No labels were found'):
        evaluation.find_labelled(tmp_path / 'shots')

    labels = tmp_path / 'labels.json'
    for content, message in (('{nope', 'not valid JSON'), ('{"images": {}}', 'needs'), ('{"images": {"two.png": []}}', 'not under'),
                             ('{"images": {"one.png": [[1, 2, 3]]}}', 'must be a list of')):
        labels.write_text(content, encoding='utf-8')
        with pytest.raises(EvaluationError, match=message):
            evaluation.find_labelled(tmp_path / 'shots', labels_file=labels)


def test_a_point_is_in_a_box_with_a_little_slack():
    box = (100, 100, 200, 150)
    assert evaluation._inside((150, 125), box) and evaluation._inside((95, 148), box) and evaluation._inside((208, 154), box)
    assert not evaluation._inside((80, 125), box) and not evaluation._inside((150, 160), box)


def test_scores_that_mean_what_they_say_have_no_gap():
    # Of the pictures scored 0.9, nine in ten are right; of those scored 0.2, two in ten.
    scores = [0.9] * 10 + [0.2] * 10
    right = [True] * 9 + [False] + [True] * 2 + [False] * 8
    table = evaluation.calibration(scores, right)

    assert table['gap'] == 0.0 and table['pictures'] == 20 and table['right'] == 11
    assert [(step['pictures'], step['mean_score'], step['share_right']) for step in table['steps']] == [(10, 0.2, 0.2), (10, 0.9, 0.9)]
    assert not table['enough_to_mean_something']       # eleven splashes say little


def test_scores_that_promise_too_much_show_a_gap():
    table = evaluation.calibration([0.95] * 40 + [1.0] * 40, [True] * 20 + [False] * 20 + [True] * 40)

    assert table['gap'] == pytest.approx(0.225)         # 0.95 was right half the time: off by 0.45, for half the pictures
    assert table['steps'][-1]['pictures'] == 80         # a score of exactly 1 is in the last step
    assert table['enough_to_mean_something']
    assert evaluation.calibration([], [])['gap'] is None


def test_one_run_of_the_model_answers_for_every_threshold(splash_detector):
    lake_picture = lake.Lake(seed=1, size=(1280, 720)).frame(3.0)
    pictures = [cv2.imread(str(demo.ASSETS / 'demo_splash.png')), cv2.imread(str(demo.ASSETS / 'demo_calm.jpg')), lake_picture]
    once = evaluation._OncePerPicture(splash_detector, lowest=0.05)

    for picture in pictures:
        for threshold in (0.05, 0.3, 0.5, 0.8, 0.95):
            direct = splash_detector.detect_all(picture, 640, threshold)
            assert once.detect_all(picture, 640, threshold) == direct, threshold
    assert len(once.seconds) == len(pictures)           # the model ran once per picture, not once per threshold


def test_a_labelled_set_is_counted_at_every_threshold(tmp_path, splash_detector):
    assert evaluation.make_synthetic_set(tmp_path / 'set', count=8, seed=3) == 8
    (tmp_path / 'set' / 'images' / 'broken.png').write_text('not a picture', encoding='utf-8')
    items, notes = evaluation.find_labelled(tmp_path / 'set')
    assert len(items) == 9 and sum(1 for item in items if item.boxes) == 4

    rows, calibration, details, unreadable, speed = evaluation.evaluate_images(items, splash_detector, thresholds=(0.5, 0.8, 0.999))

    assert unreadable == [str(tmp_path / 'set' / 'images' / 'broken.png')]
    assert [row['threshold'] for row in rows] == [0.5, 0.8, 0.999]
    assert all((row['pictures'], row['with_a_splash'], row['without']) == (8, 4, 4) for row in rows)
    # The made-up splash is made to set the model off, so at the app's setting all four are found, and nothing else.
    assert (rows[1]['tp'], rows[1]['fp'], rows[1]['fn'], rows[1]['tn']) == (4, 0, 0, 4)
    assert rows[1]['precision'] == 1.0 and rows[1]['recall'] == 1.0 and rows[1]['false_alarms_on_pictures_without'] == 0
    # Asked to be surer than it ever is, it clicks nothing: every splash is a miss and nothing is a false alarm.
    assert (rows[2]['tp'], rows[2]['fp'], rows[2]['fn'], rows[2]['tn']) == (0, 0, 4, 4)
    assert rows[2]['precision'] is None and rows[2]['recall'] == 0.0

    assert calibration['pictures'] == 8 and calibration['right'] == 4 and not calibration['enough_to_mean_something']
    with_splash = [detail for detail in details if detail['splashes']]
    assert all(detail['surest_is_a_splash'] and '0.80' in detail['clicked_at'] for detail in with_splash)
    assert all(not detail['surest_is_a_splash'] and not detail['clicked_at'] for detail in details if not detail['splashes'])
    assert speed['median'] > 0


def test_a_click_beside_the_labelled_splash_is_a_false_alarm_and_a_miss(tmp_path, splash_detector):
    splash = tmp_path / 'splash.png'
    splash.write_bytes((demo.ASSETS / 'demo_splash.png').read_bytes())
    elsewhere = evaluation.Labelled(splash, ((20.0, 20.0, 80.0, 80.0),))       # the label is nowhere near the splash
    unlabelled = evaluation.Labelled(splash)

    rows, calibration, details, _, _ = evaluation.evaluate_images([elsewhere, unlabelled], splash_detector, thresholds=(0.8,))

    assert rows[0]['outcomes'] == {'wrong place': 1, 'false alarm': 1}
    assert (rows[0]['tp'], rows[0]['fp'], rows[0]['fn']) == (0, 2, 1) and rows[0]['false_alarms_on_pictures_without'] == 1
    assert calibration['right'] == 0 and details[0]['surest_score'] >= 0.8


# ----- keeping and comparing results -----

def test_results_are_kept_in_a_file_and_read_back(tmp_path):
    rows = [evaluation.summarise('one', 'movement', [record('hit', latency=0.1)])]
    data = evaluation.results('scenarios', {'seeds': [1]}, rows, notes=['Simulated.'], extra={'a': 1})
    evaluation.write_results(tmp_path / 'results.json', data)
    read = evaluation.read_results(tmp_path / 'results.json')

    assert read == json.loads(json.dumps(data))
    assert read['schema'] == evaluation.SCHEMA and read['command'] == 'scenarios' and read['notes'] == ['Simulated.']
    assert {'python', 'system', 'processors', 'numpy', 'opencv', 'onnxruntime'} <= set(read['environment'])
    assert read['app_version'] and read['extra'] == {'a': 1}


def test_a_file_that_is_not_results_is_not_read_as_results(tmp_path):
    path = tmp_path / 'other.json'
    with pytest.raises(EvaluationError, match='could not be read'):
        evaluation.read_results(path)
    path.write_text('{nope', encoding='utf-8')
    with pytest.raises(EvaluationError, match='not valid JSON'):
        evaluation.read_results(path)
    path.write_text('{"casts": []}', encoding='utf-8')
    with pytest.raises(EvaluationError, match='not a results file from this tool'):
        evaluation.read_results(path)
    path.write_text(json.dumps({'kind': 'wow-fish-yolo evaluation', 'schema': 99, 'rows': []}), encoding='utf-8')
    with pytest.raises(EvaluationError, match='format 99'):
        evaluation.read_results(path)


def test_two_results_are_lined_up_and_only_a_clear_change_is_called_one():
    def rows(calm_hits, night_hits):
        return {'rows': [
            evaluation.summarise('calm', 'movement', [record('hit', latency=0.1)] * calm_hits + [record('miss')] * (40 - calm_hits)),
            evaluation.summarise('night', 'movement', [record('hit', latency=0.1)] * night_hits + [record('miss')] * (40 - night_hits))]}

    before, after = rows(calm_hits=36, night_hits=4), rows(calm_hits=38, night_hits=36)
    before['rows'].append(evaluation.summarise('gone', 'look', [record('quiet', bite_after=None)]))
    after['rows'].append(evaluation.summarise('new', 'both', [record('quiet', bite_after=None)]))
    result = evaluation.compare(before, after)

    by_name = {pair['name']: pair for pair in result['pairs']}
    assert by_name['calm']['beyond_chance'] == []                   # 36 and 38 of 40 could be luck
    assert by_name['night']['beyond_chance'] == ['recall']          # 4 and 36 of 40 could not
    assert by_name['night']['before']['tp'] == 4 and by_name['night']['after']['tp'] == 36
    assert result['only_before'] == [['gone', 'look']] and result['only_after'] == [['new', 'both']]


def test_tables_are_plain_columns():
    assert evaluation.table(['what', 'casts'], [['calm', 4], ['night', 12]]) == 'what   casts\n-----  -----\ncalm       4\nnight     12'
    assert evaluation.percent(None) == '-' and evaluation.percent(0.875) == '88%'
    assert evaluation.percent(1.0, [0.5101, 1.0]) == '100% (51-100)'
    row = evaluation.summarise('calm', 'movement', [record('hit', latency=0.1, by='movement', strength=1.8)])
    assert 'calm' in evaluation.cast_table([row]) and '100% (21-100)' in evaluation.cast_table([row])


# ----- the command line -----

def test_the_scenarios_can_be_listed(tool, capsys):
    assert tool.main(['scenarios', '--list']) == 0
    printed = capsys.readouterr().out
    assert all(scenario.name in printed for scenario in evaluation.scenarios())


def test_a_run_prints_a_table_says_it_is_simulated_and_keeps_the_numbers(tool, capsys, tmp_path):
    results = tmp_path / 'run.json'
    assert tool.main(['scenarios', '--match', 'pretend game', '--seeds', '1', '--casts', '1', '--details', '--json', str(results)]) == 0
    printed = capsys.readouterr().out

    assert 'simulated' in printed and 'does not show how it does in the real game' in printed
    assert 'pretend game, a fish bites' in printed and 'precision (range)' in printed
    data = evaluation.read_results(results)
    assert data['command'] == 'scenarios' and data['settings']['seeds'] == [1] and data['settings']['methods'] == ['movement']
    assert data['notes'] == ['Simulated scenes only. Not a measurement of the real game.']
    names = [row['name'] for row in data['rows']]
    assert names[:2] == ['pretend game, a fish bites', 'pretend game, no fish comes'] and 'everything' in names
    everything = next(row for row in data['rows'] if row['name'] == 'everything')
    assert everything['casts'] == 2 and everything['bites'] == 1
    assert len(data['rows'][0]['cast_details']) == 1

    assert tool.main(['compare', str(results), str(results)]) == 0
    said = capsys.readouterr().out
    rows = len(data['rows'])
    assert f'{rows} of {rows} rows are exactly the same' in said and 'Nothing changed between the two runs.' in said

    # The same counts but a bite spotted later is not "nothing changed": a check that a change alters
    # nothing has to notice it.
    later = dict(data, rows=[dict(data['rows'][0], latencies=[value + 0.2 for value in data['rows'][0]['latencies']])])
    slower = tmp_path / 'slower.json'
    slower.write_text(json.dumps(later), encoding='utf-8')
    assert tool.main(['compare', str(results), str(slower)]) == 0
    said = capsys.readouterr().out
    assert '0 of 1 rows are exactly the same' in said and 'same counts, not as late' in said
    assert 'Nothing changed' not in said


@pytest.mark.parametrize('arguments, message', [
    (['scenarios', '--only', 'weather'], '--only takes these groups'),
    (['scenarios', '--match', 'no such scenario'], 'No scenario matches'),
    (['scenarios', '--methods', 'magic'], '--methods takes movement, look and both'),
    (['video', 'nowhere.mp4', '--labels', 'nowhere.json'], 'There is no video'),
    (['images', 'nowhere'], 'There is no folder'),
    (['report', 'nowhere.zip'], 'could not be opened'),
    (['report', 'nowhere.zip', '--bite', '3'], '--bite takes CAST=SECONDS'),
    (['compare', 'nowhere.json', 'nowhere.json'], 'could not be read'),
    (['synthetic-video', 'tryout.mp4'], 'ends in .avi'),
    (['scenarios', '--seeds', '0'], '--seeds has to be between 1 and 1000, not 0'),
    (['scenarios', '--confidence', '80'], '--confidence has to be between 0.01 and 0.99'),
    (['video', 'nowhere.mp4', '--labels', 'nowhere.json', '--looks-per-second', '0'], '--looks-per-second has to be between'),
    (['video', 'nowhere.mp4', '--labels', 'nowhere.json', '--bite-window', '-1'], '--bite-window has to be between'),
    (['synthetic-set', 'tryout', '--count', '0'], '--count has to be between'),
])
def test_a_mistake_on_the_command_line_is_said_in_words_not_as_a_crash(tool, capsys, arguments, message):
    assert tool.main(arguments) == 2
    assert message in capsys.readouterr().err


def test_a_video_is_measured_from_the_command_line(tool, capsys, tmp_path):
    evaluation.make_synthetic_video(tmp_path / 'lake.avi', seed=2, size=(640, 360), frames_per_second=10,
                                    casts=((1.0, 5.2),), length=8.5)
    results = tmp_path / 'video.json'
    assert tool.main(['video', str(tmp_path / 'lake.avi'), '--labels', str(tmp_path / 'lake.json'), '--methods', 'movement',
                      '--crop', '0,0,640,360', '--name', 'my lake, HDR off', '--json', str(results)]) == 0
    printed = capsys.readouterr().out

    assert 'lake.avi: 640 x 360, 8.5 s at 10.0 frames a second. 1 casts written down, 1 with a bite.' in printed
    assert 'Cast by cast, by movement:' in printed and 'hit' in printed
    data = evaluation.read_results(results)
    assert data['command'] == 'video' and data['rows'][0]['tp'] == 1 and data['settings']['crop'] == [0, 0, 640, 360]
    assert data['rows'][0]['name'] == 'my lake, HDR off' and data['settings']['video'] == 'lake.avi'

    assert tool.main(['video', str(tmp_path / 'lake.avi'), '--labels', str(tmp_path / 'lake.json'), '--crop', '1,2,3']) == 2
    assert '--crop takes four whole numbers' in capsys.readouterr().err


def test_screenshots_and_a_report_are_measured_from_the_command_line(tool, capsys, tmp_path):
    assert tool.main(['synthetic-set', str(tmp_path / 'set'), '--count', '4']) == 0
    assert tool.main(['images', str(tmp_path / 'set'), '--json', str(tmp_path / 'images.json')]) == 0
    printed = capsys.readouterr().out
    assert '4 pictures, 2 of them labelled with a splash' in printed and '<- the app' in printed
    assert 'an illustration, not a measurement' in printed             # four pictures say nothing about the score
    data = evaluation.read_results(tmp_path / 'images.json')
    assert data['command'] == 'images' and not data['calibration']['enough_to_mean_something']
    assert [row['threshold'] for row in data['rows']] == list(evaluation.DEFAULT_THRESHOLDS)

    bite_after = pretend_report(tmp_path / 'report.zip')
    assert tool.main(['report', str(tmp_path / 'report.zip'), '--methods', 'movement', '--bite', f'7={bite_after}']) == 0
    printed = capsys.readouterr().out
    assert 'cast-0007' in printed and 'look at' in printed and 'movement at' in printed and 'hit' in printed

    pretend_report(tmp_path / 'bare.zip', with_pictures=False)
    assert tool.main(['report', str(tmp_path / 'bare.zip')]) == 2
    assert 'saved without its pictures' in capsys.readouterr().err


def test_measuring_never_loads_anything_that_touches_the_screen_keyboard_or_mouse():
    code = ('import sys; sys.argv = ["evaluate.py", "scenarios", "--match", "pretend game, no fish", "--seeds", "1", "--casts", "1"]\n'
            'import runpy\n'
            'try:\n'
            '    runpy.run_path("tools/evaluate.py", run_name="__main__")\n'
            'except SystemExit as stop:\n'
            '    assert stop.code == 0, stop.code\n'
            'banned = ("pyautogui", "mss", "pynput", "Quartz", "win32api", "win32gui", "fishbot.platforms.windows",\n'
            '          "fishbot.platforms.macos", "fishbot.service", "fishbot.server", "fishbot.assistant")\n'
            'print("LOADED", [name for name in banned if name in sys.modules])\n')
    ran = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=120)

    assert ran.returncode == 0, ran.stderr
    assert 'LOADED []' in ran.stdout


# ----- the simulated lake, now part of the app's package -----

def test_the_lake_moved_and_the_old_name_still_works():
    from tests import lake as old_place
    assert old_place.Lake is lake.Lake and old_place.BOBBER_BOX == lake.BOBBER_BOX
    assert lake.PICTURE == ROOT / 'example.png' and lake.PICTURE.is_file()


def test_a_picture_in_a_folder_with_other_letters_in_its_name_is_read(tmp_path):
    folder = tmp_path / 'Angeln für Jürgen 釣り'
    path = picture_file(folder / 'calm.png', value=90)
    assert path.is_file() and evaluation.read_picture(path).shape == (36, 64, 3)
    assert evaluation.read_picture(folder / 'nothing.png') is None

    items, _ = evaluation.find_labelled(folder, no_bites=True)
    assert len(items) == 1


def test_the_water_can_be_recoloured_and_the_bobber_keeps_its_colours():
    black = lake.Lake(seed=1, size=(640, 360), recolour=lambda picture: np.zeros_like(picture))
    black._ripple = 0.0
    spot = (1100, 700)
    black.cast(10.0, spot=spot, bite_after=None)
    picture = black.frame(13.0)
    x, y = (int(value) for value in black.on_screen(spot))

    assert picture[y - 8:y + 8, x - 8:x + 8].max() > 100        # the bobber is there, in its own colours
    assert picture[:, :100].max() == 0 and picture[:, -100:].max() == 0     # and everything away from it and its line is black


def test_water_only_is_the_scene_with_nothing_on_it():
    scene = lake.Lake(seed=1, size=(640, 360))
    assert np.array_equal(scene.water_only(2.0), scene.frame(2.0))          # before any cast there is nothing on it
    scene.cast(10.0, spot=(1100, 700), bite_after=None)
    assert not np.array_equal(scene.water_only(13.0), scene.frame(13.0))    # the bobber
    assert not np.array_equal(scene.water_only(13.0), scene.water_only(13.0, ripples_at=110.0))


def test_a_missing_screenshot_is_said_plainly(monkeypatch, tmp_path):
    monkeypatch.setattr(lake, 'PICTURE', tmp_path / 'example.png')
    with pytest.raises(FileNotFoundError, match='made from'):
        lake.Lake()
