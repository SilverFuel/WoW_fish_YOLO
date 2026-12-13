"""Screen capture plus detection: where on the screen is the splash, if anywhere."""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from fishbot.motion import BobberWatcher
from fishbot.pictures import screen_to_bgr, shrink
from fishbot.settings import SCAN_AREAS

STRIDE = 32  # the model's input sides are multiples of this (the same number as in fishbot.detector)
PREVIEW_WIDTH = 720
CANDIDATE_SCORE = 0.05  # below this the best box is noise and is not drawn
# A bobber does not land at the very edge of the window, where the game's interface sits.
EDGE_MARGIN = 0.05
TRAINED_SHAPE = 16 / 9  # width to height of the pictures the model learnt from
# A splash is a small part of the picture: its box is between these shares of the window's width and height.
SMALLEST_BOX, LARGEST_BOX = 0.005, 0.35


class ScreenGrabber:
    """Grabs screen regions as BGR arrays. mss handles are per thread, so one is kept for each."""

    def __init__(self):
        self._local = threading.local()

    def grab(self, region):
        screen = getattr(self._local, 'screen', None)
        if screen is None:
            import mss
            # mss.MSS is the current name; older releases only have mss.mss.
            screen = self._local.screen = (getattr(mss, 'MSS', None) or mss.mss)()
        return screen_to_bgr(screen.grab(region))

    def close(self):
        """Let go of this thread's capture handles. Every session and every check runs on its own
        thread, and a handle that is never closed keeps a screen-sized picture in memory."""
        screen = getattr(self._local, 'screen', None)
        if screen is not None:
            self._local.screen = None
            try:
                screen.close()
            except Exception:
                pass


def scan_region(region, fraction):
    """The centred part of ``region`` that is ``fraction`` of its width and height."""
    width = max(1, int(round(region['width'] * fraction)))
    height = max(1, int(round(region['height'] * fraction)))
    return {'left': region['left'] + (region['width'] - width) // 2,
            'top': region['top'] + (region['height'] - height) // 2,
            'width': width, 'height': height}


@dataclass(frozen=True)
class Sighting:
    """One look at the game: the pixels, the best candidate and whether it clears the threshold."""
    frame: np.ndarray
    detection: object
    confident: bool
    offset: tuple = (0, 0)  # where the scanned area starts inside ``frame``, in pixels
    scan_size: tuple | None = None  # (width, height) of the scanned area in pixels, if it is a part
    note: str = ''  # why a confident candidate was not accepted, in words
    movement: object = None  # what the bobber watcher made of this look (motion.Movement), if it is in use
    by: str = ''  # how a bite was spotted: 'look' (the model), 'movement' (the bobber watcher), or '' for none


@dataclass(frozen=True)
class NoCandidate:
    """What stands in for the model's answer when the model was not asked."""
    score: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0

    @property
    def center(self):
        return 0.0, 0.0


NO_CANDIDATE = NoCandidate()
BOBBER_SIZE = 0.05  # a bobber's rough width and height as shares of the window, for the size rule
NOT_OURS = "away from your bobber, so probably someone else's"   # why a sure splash is not clicked


class Vision:
    """Looks at the game and says where a bite is, if there is one.

    A bite can be spotted in two ways. By its look: the trained model recognises the splash. By its
    movement: the bobber is found after the cast and watched for the burst of a bite, which needs
    pictures from just before the cast (``before_cast``) and to be told when it happens (``cast_started``).
    ``spot_bites_by`` chooses 'look', 'movement' or 'both'.

    The trained model is only needed to go by look. ``detector`` may be None when going by movement
    alone, and this module does not load the model's library, so a movement-only session never does.
    """

    def __init__(self, detector, grabber, confidence, scan_area, spot_bites_by='look', clock=time.monotonic):
        self._detector = detector
        self._grabber = grabber
        self._confidence = confidence
        self._fraction, self._size = SCAN_AREAS[scan_area]
        self._by_look = spot_bites_by in ('look', 'both')
        if self._by_look and detector is None:
            raise ValueError('going by look needs the trained model')
        self._watcher = BobberWatcher() if spot_bites_by in ('movement', 'both') else None
        self._clock = clock
        self._cast_at = None
        self.last = None
        self.looks = 0  # how many pictures have been taken; lets the page tell a new one from the last
        self.blank_streak = 0  # how many pictures in a row were black

    # ----- for spotting a bite by movement -----

    def before_cast(self, region):
        """Take a picture of the water as it is just before a cast. Call a few times."""
        if self._watcher is None:
            return None
        frame = self._grabber.grab(scan_region(region, self._fraction))
        self._watcher.before_cast(frame)
        self.last = Sighting(frame, NO_CANDIDATE, False)
        self.looks += 1
        return self.last

    def forget_last(self):
        """Throw away the picture just taken, unseen. Used when the game lost the front while it was
        being taken, so it may show something else."""
        self.last = None

    def cast_started(self):
        self._cast_at = self._clock()
        if self._watcher is not None:
            self._watcher.cast_started()

    @property
    def bobber_still_out(self):
        """Whether the bobber that was found after the cast is still floating there."""
        movement = self.last.movement if self.last is not None else None
        return bool(movement is not None and movement.phase == 'watching' and movement.still_out)

    @property
    def cast_is_over(self):
        """Whether the bobber that was being watched has been pulled in: nothing can bite any more."""
        movement = self.last.movement if self.last is not None else None
        return bool(movement is not None and movement.phase == 'gone')

    def why_no_bite(self, best_score):
        """What to say about a cast that ended with no bite seen, given the model's best score in it."""
        parts = []
        watcher = self._watcher
        if watcher is not None and watcher.ready:
            if not watcher.found:
                parts.append('It could not find your bobber after the cast.')
            else:
                # Movement is measured against what counts as a bite: 1.0 would have been one. It is
                # a share of that mark, not a chance of anything, so it is not given as a percentage.
                strongest = min(watcher.peak_strength, 0.99)
                watched = 'It watched your bobber until it was pulled in' if watcher.pulled_in else 'It watched your bobber'
                parts.append(f'{watched}, and it never moved like a bite.' if strongest < 0.05 else
                             f'{watched}, and the most it moved was {strongest:.1f} times what a bite takes.')
        if self._by_look and best_score is not None:
            scored, needed = round(best_score * 100), round(self._confidence * 100)
            if scored >= 5 and scored < needed:
                parts.append(f'{"By its look, the" if parts else "The"} closest thing it saw scored {scored}%, and it needs {needed}%.')
            elif scored < 5 and not parts:
                parts.append('It saw nothing that looked like one.')
        return ' '.join(parts)

    def _input_size(self, width, height):
        """The detector's input size for an area of this shape.

        The model learnt the bobber at the size it has in a 16:9 picture shrunk to 640 wide. A wider
        area shrunk to that same width would make the bobber smaller than anything it learnt, so a
        wider area gets a proportionally wider input and the bobber keeps its size.
        """
        widest = TRAINED_SHAPE * height
        if width <= widest * 1.02:
            return self._size
        return int(math.ceil(self._size * width / widest / STRIDE)) * STRIDE

    def _choose(self, candidates, origin, to_screen, region, ours=None):
        """Pick what to act on: the surest candidate that is sure enough and passes the position and size
        rules. A surer one that fails them does not hide it.

        ``ours`` is the square around our own bobber (x1, y1, x2, y2, in the picture's pixels) while the
        movement watcher is watching it. A splash outside it is somebody else's bite, however sure the
        model is. (Measured with tools/evaluate.py: without this, another angler's bite was clicked
        in every cast where one came first.)

        Returns (candidate, its screen position, whether to act on it, why the surest one was held back).
        """
        def on_screen(candidate):
            return (int(origin[0] + candidate.center[0] * to_screen[0]),
                    int(origin[1] + candidate.center[1] * to_screen[1]))

        held_back = ''
        for candidate in candidates:
            if candidate.score < self._confidence:
                break
            box = ((candidate.x2 - candidate.x1) * to_screen[0], (candidate.y2 - candidate.y1) * to_screen[1])
            note = implausible(on_screen(candidate), box, region)
            if not note and ours is not None and not (ours[0] <= candidate.center[0] <= ours[2]
                                                      and ours[1] <= candidate.center[1] <= ours[3]):
                note = NOT_OURS
            if not note:
                return candidate, on_screen(candidate), True, ''
            held_back = held_back or note
        return candidates[0], on_screen(candidates[0]), False, held_back

    def find_splash(self, region):
        """Return the screen position of a bite inside the window ``region``, or None."""
        scan = scan_region(region, self._fraction)
        frame = self._grabber.grab(scan)
        self.looks += 1
        self.blank_streak = self.blank_streak + 1 if looks_blank(frame) else 0

        # Frame pixels are not always screen units (scaled displays), so convert explicitly.
        to_screen = scan['width'] / frame.shape[1], scan['height'] / frame.shape[0]
        origin = (scan['left'], scan['top'])

        movement = None
        if self._watcher is not None and self._cast_at is not None:
            # Fed every look, also when the model then speaks, so it never loses its place.
            movement = self._watcher.look(frame, self._clock() - self._cast_at)

        detection, position, confident, note, by = NO_CANDIDATE, None, False, '', ''
        if self._by_look:
            candidates = self._detector.detect_all(frame, self._input_size(frame.shape[1], frame.shape[0]), self._confidence)
            # While our own bobber is being watched, only a splash at it is ours.
            ours = movement.box if movement is not None and movement.phase == 'watching' else None
            detection, position, confident, note = self._choose(candidates, origin, to_screen, region, ours)
            by = 'look' if confident else ''

        if movement is not None and movement.bite and not confident:
            position = (int(origin[0] + movement.bobber[0] * to_screen[0]), int(origin[1] + movement.bobber[1] * to_screen[1]))
            note = implausible(position, (BOBBER_SIZE * region['width'], BOBBER_SIZE * region['height']), region)
            confident, by = not note, '' if note else 'movement'

        self.last = Sighting(frame, detection, confident, note=note, movement=movement, by=by)
        return position if confident else None

    def survey(self, region):
        """Look at the whole window once, for the setup check: scans the same area the bot would."""
        frame = self._grabber.grab(region)
        height, width = frame.shape[:2]
        scan_width, scan_height = max(1, int(round(width * self._fraction))), max(1, int(round(height * self._fraction)))
        left, top = (width - scan_width) // 2, (height - scan_height) // 2

        detection, confident, note = NO_CANDIDATE, False, ''
        if self._by_look:
            candidates = self._detector.detect_all(frame[top:top + scan_height, left:left + scan_width],
                                                   self._input_size(scan_width, scan_height), self._confidence)
            # The same choice as a real look, so a green box means "it would click this".
            to_screen = region['width'] / width, region['height'] / height
            origin = (region['left'] + left * to_screen[0], region['top'] + top * to_screen[1])
            detection, _, confident, note = self._choose(candidates, origin, to_screen, region)
        self.last = Sighting(frame, detection, confident,
                             offset=(left, top), scan_size=(scan_width, scan_height), note=note)
        self.looks += 1
        return self.last


def implausible(position, box, region):
    """Why a confident sighting should still not be clicked, in words; '' if it looks like a bite.

    ``position`` and ``box`` (width, height) are in screen units; ``region`` is the game window.
    """
    x, y = position[0] - region['left'], position[1] - region['top']
    width, height = region['width'], region['height']

    if not (EDGE_MARGIN * width <= x <= (1 - EDGE_MARGIN) * width
            and EDGE_MARGIN * height <= y <= (1 - EDGE_MARGIN) * height):
        return 'too close to the edge of the game window'
    if not (SMALLEST_BOX * width <= box[0] <= LARGEST_BOX * width
            and SMALLEST_BOX * height <= box[1] <= LARGEST_BOX * height):
        return 'the wrong size for a bobber splash'
    return ''


def render_preview(sighting):
    """Draw what the bot saw as a JPEG: the scanned area and the best candidate box."""
    frame = sighting.frame
    image, scale = shrink(frame, PREVIEW_WIDTH)
    if image is frame:
        image = frame.copy()  # the boxes are drawn on a copy, never on the picture itself

    left, top = sighting.offset
    if sighting.scan_size is not None and sighting.scan_size != (frame.shape[1], frame.shape[0]):
        width, height = sighting.scan_size
        cv2.rectangle(image, (int(left * scale), int(top * scale)),
                      (int((left + width) * scale), int((top + height) * scale)), (255, 200, 60), 2)

    detection = sighting.detection
    if detection.score >= CANDIDATE_SCORE:
        color = (80, 220, 80) if sighting.confident and sighting.by != 'movement' else (40, 180, 255)
        cv2.rectangle(image, (int((detection.x1 + left) * scale), int((detection.y1 + top) * scale)),
                      (int((detection.x2 + left) * scale), int((detection.y2 + top) * scale)), color, 2)

    # Where it thinks the bobber is: white while it watches, green when that is what it clicks.
    movement = sighting.movement
    if movement is not None and movement.box is not None:
        x1, y1, x2, y2 = movement.box
        color = (80, 220, 80) if sighting.by == 'movement' else (245, 245, 245)
        cv2.rectangle(image, (int((x1 + left) * scale), int((y1 + top) * scale)),
                      (int((x2 + left) * scale), int((y2 + top) * scale)), color, 2 if sighting.by == 'movement' else 1)

    encoded, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 72])
    return data.tobytes() if encoded else b''


BLANK_CHECK_STEP = 8  # every eighth pixel each way is plenty to tell a black picture from a game


def looks_blank(frame):
    """True when a capture is a flat black image, which is what a blocked screen capture returns."""
    return int(frame[::BLANK_CHECK_STEP, ::BLANK_CHECK_STEP].max()) < 8
