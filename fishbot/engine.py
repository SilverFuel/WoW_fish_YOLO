"""The fishing loop: cast, watch for a bite, click the bobber, repeat.

Safeguards live here too. They work in layers: only act when it is safe (the game is in front,
the user is not using the mouse), only click what plausibly is a bite, notice when the pattern
of clicks stops looking like fishing, and when in doubt stop and say why rather than try to
fix anything by pressing more keys.

Two rules hold in every state of the loop, and everything else is built on them:

- A request to stop is never lost and nothing is sent after it. Every key press, pointer move and
  click goes through one door (``_send``), which looks at the request first.
- The time limit is one moment on the clock, set when the session is asked for. It is looked at
  before every wait and before every input, so nothing is sent after it either. Time spent paused
  or waiting counts towards it.

What the loop can know is what it did, not what the game made of it. It counts casts, clicks and
casts that ended with no bite seen. It cannot see whether a click caught a fish, so it never says so.
"""
from __future__ import annotations

import collections
import enum
import random
import threading
import time
from dataclasses import dataclass

LURE_APPLY_WAIT_SEC = 5
POLL_INTERVAL_SEC = 0.1

# The bobber is still in the air this soon after casting, so nothing seen yet can be a bite.
SETTLE_AFTER_CAST_SEC = 1.0
# Before the first cast, and after a wait or a pause, the mouse has to be left alone for this long.
STILL_BEFORE_START_SEC = 0.7
# If that takes longer than this, say what the bot is waiting for.
MENTION_MOUSE_AFTER_SEC = 2.0
POINTER_MOVED_PX = 8          # the mouse counts as still while it stays within this
# Taking the mouse back means moving it clearly, not a hand resting on it: this far, or this share of
# the game window's width, whichever is more. The click goes to the bite itself, so a small drift is harmless.
TOOK_THE_MOUSE_PX = 40
TOOK_THE_MOUSE_SHARE = 0.03
# To spot a bite by movement, the water is looked at a few times just before each cast.
PICTURES_BEFORE_CAST = 3
BEFORE_CAST_GAP_SEC = 0.15
# In some versions of the game the bobber floats longer than the wait that was set. While it can
# be seen still floating, the cast is given this much longer before casting again.
LONGEST_EXTRA_WAIT_SEC = 15.0
# After the bot pauses itself, a press of the pause key within this time means "pause", not "resume".
KEEP_OWN_PAUSE_SEC = 5.0
# A bite this soon after casting, this many times running, is not fishing: something on screen
# keeps looking like a splash.
TOO_FAST_SEC = 2.0
TOO_FAST_STREAK = 3
# The bobber lands somewhere new on every cast, while something that does not move is seen on the
# same pixels again and again. This many of the last few clicks on one spot stop the bot. The
# spot is as wide as a detection wobbles: a share of the window, with a floor for small windows.
SAME_SPOT_COUNT = 4
CATCHES_REMEMBERED = 8
SAME_SPOT_SHARE = 0.004
SAME_SPOT_MIN_PX = 6
# Recasting this often within this many seconds means every cast is being cut short.
CAST_BURST_COUNT = 8
CAST_BURST_SEC = 20.0
# This many black pictures in a row: a loading screen, a disconnect, or the display is off.
BLANK_LOOKS = 15
# In practice mode, how long to wait after a sighting before looking again.
PRACTICE_PAUSE_SEC = 3.0
# A single test cast does not wait for ever for the game or the mouse. After this long it ends and says why.
SINGLE_ATTEMPT_WAIT_SEC = 30.0
# How long a request to stop waits for a key press or click that is already on its way to finish.
INPUT_IN_FLIGHT_WAIT_SEC = 1.0

# What the loop is doing right now, for the interface.
WAITING = 'waiting'  # the game window is not in front
PAUSED = 'paused'
FISHING = 'fishing'
PRACTICE = 'practice'  # watching only; nothing is pressed or clicked
STOPPED = 'stopped'


class CastResult(enum.Enum):
    CLICKED = 'clicked'          # a bite was seen and the bobber was right-clicked
    MISSED = 'missed'            # the cast ended and no bite was seen
    INTERRUPTED = 'interrupted'  # the cast was cut short: the game lost the front, the mouse was taken, a stop...


@dataclass
class Stats:
    """What the loop did. None of these says a fish was caught: that cannot be seen from here."""
    casts: int = 0                # times the fishing key was pressed
    clicks: int = 0               # times the bobber was right-clicked; what the click caught is not known
    missed: int = 0               # casts that ended with no bite seen
    misses_in_a_row: int = 0
    interrupted: int = 0          # casts cut short after the key was pressed
    by_look: int = 0              # bites spotted by the vision model
    by_movement: int = 0          # bites spotted by the bobber's movement
    practice_detections: int = 0  # in practice: bites it saw and would have clicked


class StopRequest:
    """A request to end the session. It can be made before the fishing loop exists, by any thread,
    and it is never lost: the first reason given is the one that is kept."""

    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self.reason = ''
        self.safeguard = False
        self.by_user = False

    def ask(self, reason='Stopped.', safeguard=False, by_user=False):
        """Ask for the stop. Returns True if this was the first request."""
        with self._lock:
            if self._event.is_set():
                return False
            self.reason, self.safeguard, self.by_user = reason, safeguard, by_user
            self._event.set()
            return True

    def is_set(self):
        return self._event.is_set()


def _far_apart(a, b, distance):
    return abs(a[0] - b[0]) > distance or abs(a[1] - b[1]) > distance


class FishingBot:
    """Runs the fishing loop until stopped.

    Keys and clicks are only sent while the game window is in the foreground, so switching to
    another application makes the bot wait instead of typing into it. ``stop``, ``set_paused``
    and ``toggle_pause`` may be called from other threads (the hotkeys and the interface).

    ``on_click(x, y, practice)`` is called right after each right-click (or, in practice mode,
    instead of it), so the caller can keep a record of what was clicked.

    ``stop_request`` lets the caller ask for a stop before this object exists. ``started_at`` is the
    moment on ``clock`` the session was asked for, which is where the time limit counts from.
    ``single_attempt`` is the test cast: the fishing key is pressed at most once, whatever happens,
    and how that one attempt ended is left in ``attempt_outcome``.
    """

    def __init__(self, settings, window, vision, controls, clock=time.monotonic, idle=time.sleep, log=print,
                 on_click=None, practice=False, on_look=None, stop_if_mouse_moves=False, single_attempt=False,
                 stop_request=None, started_at=None):
        self._settings = settings
        self._practice = practice  # watch only: nothing is pressed or clicked
        self._window = window
        self._vision = vision
        self._controls = controls
        self._clock = clock
        self._idle = idle
        self._log = log
        self._on_click = on_click
        self._on_look = on_look          # called with (cast number, seconds since the cast, what was seen)
        self._best_this_cast = None      # the highest score the vision model gave during the current cast
        self.why_no_bite = ''            # the reason given for the last cast that ended without a click
        self._single_attempt = single_attempt
        self.attempt_outcome = ''        # of a single attempt: 'clicked', 'no_bite', 'interrupted' or 'stopped'
        self.interrupted_by = ''         # why the last cast was cut short, in words
        self._cast_key_pressed = False   # in a single attempt: the one press has been used
        self._cast_was_made = False      # whether the cast now being handled got as far as pressing the key
        # A single test cast has nobody to press Resume for it, so it ends instead of pausing.
        self._stop_if_mouse_moves = stop_if_mouse_moves or single_attempt
        self._window_width = 0           # of the game window, from the last look
        self._bring_game_forward = False  # asked for by Resume, done by the fishing loop
        self._stop = stop_request if stop_request is not None else StopRequest()
        # Held while a key press, pointer move or click is on its way, so a stop can wait for it to finish.
        self._input_lock = threading.RLock()
        self._paused = threading.Event()
        self._paused_itself_at = None
        self._last_lure = None
        self._started = started_at
        self._deadline = None
        self._pointer = None            # where the pointer has to be: where the bot left it
        self._mouse_must_settle = True  # before the first cast, and again after every wait or pause
        self._settling_at = None
        self._settling_since = None
        self._cast_times = collections.deque()
        self._fast_in_a_row = 0
        self._spots = collections.deque(maxlen=CATCHES_REMEMBERED)
        self.stats = Stats()
        self.state = WAITING
        self.waiting_for = 'game'  # while WAITING: 'game' (not the window in front) or 'mouse' (not still yet)
        self._set_deadline()

    # ----- control from outside -----

    @property
    def stop_reason(self):
        return self._stop.reason

    @property
    def stopped_by_safeguard(self):
        return self._stop.safeguard

    def stop(self, reason='Stopped.', safeguard=False, by_user=False):
        """Stop for good. The first reason given is the one that is kept.

        Nothing new is sent once this has been called. A key press or click that was already on
        its way is given a moment to finish, so that when this returns nothing is still being sent.
        """
        self._stop.ask(reason, safeguard, by_user)
        if self._input_lock.acquire(timeout=INPUT_IN_FLIGHT_WAIT_SEC):
            self._input_lock.release()

    def set_paused(self, paused, message=None):
        if paused == self._paused.is_set():
            return
        if paused and self._single_attempt:
            # A paused test cast would never end, and resuming it would be a second attempt.
            self._end_single_attempt('interrupted', 'it was paused')
            return
        # Whichever way this goes, the next cast waits for the mouse to be left alone again.
        self._require_still_mouse()
        if paused:
            self._paused.set()
            self._log(message or 'Paused.')
        else:
            self._paused_itself_at = None
            # Resume is normally pressed on the page, which leaves the browser in front.
            self._bring_game_forward = True
            self._paused.clear()
            self._log('Resumed.')

    def toggle_pause(self):
        """The pause key. Right after the bot paused itself, a press means "pause", so it stays paused."""
        paused_itself = self._paused_itself_at
        if (self._paused.is_set() and paused_itself is not None
                and self._clock() - paused_itself < KEEP_OWN_PAUSE_SEC):
            self._paused_itself_at = None
            self._log('Still paused. Press the pause key again to resume.')
            return
        self.set_paused(not self._paused.is_set())

    @property
    def paused(self):
        return self._paused.is_set()

    def elapsed_seconds(self):
        return 0 if self._started is None else self._clock() - self._started

    def seconds_left(self):
        """Until the time limit, or None when there is none."""
        return None if self._deadline is None else max(0.0, self._deadline - self._clock())

    # ----- the end of the session: a stop, or the time limit -----

    def _set_deadline(self):
        minutes = self._settings.stop_after_minutes
        if self._started is not None and minutes:
            self._deadline = self._started + minutes * 60

    def _stopped(self):
        """Whether the session is over: a stop was asked for, or its time is up.

        Looked at before every wait and before every input, in every state.
        """
        if self._stop.is_set():
            return True
        if self._deadline is not None and self._clock() >= self._deadline:
            self._stop.ask(f'Stopped: your {self._settings.stop_after_minutes} minute limit is up.')
            return True
        return False

    def _send(self, action):
        """The one door every key press, pointer move and click goes through.

        Nothing passes once a stop has been asked for, the time is up, or the bot is paused.
        Returns whether the action was sent.
        """
        with self._input_lock:
            if self._stopped() or self._paused.is_set():
                return False
            action()
            return True

    # ----- the loops -----

    def run(self):
        if self._started is None:
            self._started = self._clock()
            self._set_deadline()

        try:
            if self._practice:
                # Nothing at all is sent in practice, not even the request to bring the game forward.
                self._watch_only()
            else:
                self._send(self._window.focus)
                self._fish()
        finally:
            if self._single_attempt and not self.attempt_outcome:
                self.attempt_outcome = 'stopped'
            self.state = STOPPED

    def _fish(self):
        while self._wait_until_ready():
            if self._limit_reached():
                break

            self._apply_lure_if_due()
            result = self._cast()

            if result is CastResult.MISSED:
                self.stats.missed += 1
                self.stats.misses_in_a_row += 1
                self._fast_in_a_row = 0
                self._log(self._why_no_bite())
            elif result is CastResult.INTERRUPTED and self._cast_was_made:
                self.stats.interrupted += 1

            if self._single_attempt:
                # One attempt, whatever came of it. An interrupted test is an outcome, not a reason to cast again.
                if result is CastResult.CLICKED:
                    self._end_single_attempt('clicked')
                elif result is CastResult.MISSED:
                    self._end_single_attempt('no_bite')
                else:
                    self._end_single_attempt('interrupted', self.interrupted_by or 'it was cut short')
                break
            if result is CastResult.INTERRUPTED:
                continue

            self._sleep(random.randrange(0, 3))

    def _end_single_attempt(self, outcome, why=''):
        """Settle how the one test cast ended, and stop. The first outcome is the one that is kept."""
        if self.attempt_outcome:
            return
        if self._stop.is_set() and outcome == 'interrupted':
            # Someone stopped it, the time ran out, or a safeguard did: that reason is already kept.
            self.attempt_outcome = 'stopped'
            return
        self.attempt_outcome = outcome
        if outcome == 'clicked':
            reason = 'The test cast is done.'
        elif outcome == 'no_bite':
            reason = f'The test cast saw no bite. {self.why_no_bite}'.strip()
        else:
            cast_again = 'It did not cast again.' if self._cast_key_pressed else 'Nothing was pressed.'
            reason = f'The test cast was interrupted: {why}. {cast_again}'
        self._stop.ask(reason)

    def _watch_only(self):
        """Practice mode: look for the splash and say what would be clicked, without any input."""
        self._log('Practice: watching only. Cast in the game yourself. Nothing is pressed or clicked.')
        frame_interval = 1 / self._settings.checks_per_second

        while self._wait_until_ready():
            if self._limit_reached():
                break

            frame_started = self._clock()
            region = self._window.capture_region()
            if region is None:
                self._sleep(frame_interval)
                continue

            position = self._vision.find_splash(region)
            if self._picture_is_not_of_the_game():
                continue
            if self._screen_is_blank():
                break
            self._note_look(self.elapsed_seconds())
            if position is not None:
                self.stats.practice_detections += 1
                self._record_click(*position, practice=True)
                self._log(f'Practice: it would have clicked the bobber now ({self.stats.practice_detections} so far).')
                self._sleep(PRACTICE_PAUSE_SEC)

            self._sleep(frame_interval - (self._clock() - frame_started))

    # ----- safeguards -----

    def _trip(self, reason):
        """Stop because something does not look right. The bot never tries to fix it with more input."""
        self.stop(reason, safeguard=True)

    def _limit_reached(self):
        if self._stopped():  # includes the time limit
            return True

        clicks = self._settings.stop_after_clicks
        if clicks and self.stats.clicks >= clicks:
            self.stop(f'Stopped: you reached your limit of {clicks} click{"" if clicks == 1 else "s"} on the bobber.')
            return True

        misses = self._settings.stop_after_misses
        if misses and self.stats.misses_in_a_row >= misses:
            what = 'no bite seen on the last cast' if misses == 1 else f'no bite seen in {misses} casts in a row'
            advice = ('Check that the fishing key is right, and that the game is zoomed all the way in '
                      'with the buttons and bars hidden.')
            if 'could not find your bobber' in self.why_no_bite:
                advice = (f'{self.why_no_bite} The bobber has to land in the picture, on open water: zoom all the '
                          'way in, face the water and hide the buttons and bars.')
            elif 'closest thing' in self.why_no_bite and 'watched your bobber' not in self.why_no_bite:
                advice = (f'{self.why_no_bite} If it keeps coming that close, lower "Score needed to count as a bite" '
                          'under Detection in the settings.')
            elif self.why_no_bite:
                advice = f'{self.why_no_bite} {advice}'
            self._trip(f'Stopped: {what}. {advice}')
            return True

        return False

    def _recasting_too_often(self):
        """Checked before the key is pressed: would this cast be one too many in a short time?"""
        now = self._clock()
        while self._cast_times and now - self._cast_times[0] > CAST_BURST_SEC:
            self._cast_times.popleft()

        if len(self._cast_times) >= CAST_BURST_COUNT:
            self._trip('Stopped: casting kept getting interrupted, so it stopped pressing the key. '
                       'Check that nothing in the game is in the way.')
            return True
        return False

    def _screen_is_blank(self):
        if getattr(self._vision, 'blank_streak', 0) >= BLANK_LOOKS:
            self._trip('Stopped: the game screen went black. That is usually a loading screen or a disconnect.')
            return True
        return False

    def _not_a_plausible_catch(self, seconds_since_cast, spot, window_width):
        """Judge a sighting against the recent ones before clicking it. Trips the bot if they look wrong."""
        self._fast_in_a_row = self._fast_in_a_row + 1 if seconds_since_cast < TOO_FAST_SEC else 0
        if self._fast_in_a_row >= TOO_FAST_STREAK:
            self._trip('Stopped: it kept seeing a bite the moment it cast, which a real fish never does. '
                       'Something else on screen is fooling it. "What it clicked" shows what.')
            return True

        # Real bites in between do not hide a spot that keeps coming back, so this looks at the
        # last few clicks together rather than at an unbroken run.
        tolerance = max(SAME_SPOT_MIN_PX, SAME_SPOT_SHARE * window_width)
        self._spots.append(spot)
        here = sum(1 for earlier in self._spots if not _far_apart(earlier, spot, tolerance))
        if here >= SAME_SPOT_COUNT:
            self._trip('Stopped: it kept clicking the very same spot, and a bobber never lands twice in the same place. '
                       'Something else on screen is fooling it. "What it clicked" shows what.')
            return True

        return False

    def _pointer_now(self):
        position = getattr(self._controls, 'position', None)
        if position is None or not self._settings.pause_on_mouse_move:
            return None
        x, y = position()
        return int(x), int(y)

    def _expect_pointer_at(self, x, y):
        """After the bot moves the pointer, this is where it must be. Anywhere else means the user
        interfered, even if that happened while the bot was moving it."""
        self._pointer = (int(x), int(y)) if self._pointer_now() is not None else None

    def _user_took_the_mouse(self):
        """Whether the pointer is somewhere the bot did not leave it. If so, pause and hand over."""
        now = self._pointer_now()
        if now is None or self._pointer is None or not _far_apart(now, self._pointer, self._took_the_mouse_distance()):
            return False

        self.interrupted_by = 'the mouse was moved'
        self._let_go('Paused because you moved the mouse. Press Resume when you are ready.',
                     'Stopped: the mouse moved, so it let go. Keep your hand off the mouse and try again.')
        return True

    def _let_go(self, paused, stopped):
        """Hand the mouse over: pause, or in a test cast, which has nobody to resume it, stop."""
        if self._single_attempt:
            self._end_single_attempt('interrupted', self.interrupted_by or 'the mouse was moved')
            return
        if self._stop_if_mouse_moves:
            self.stop(stopped)
            return
        self._paused_itself_at = self._clock()
        self.set_paused(True, paused)

    def _took_the_mouse_distance(self):
        return max(TOOK_THE_MOUSE_PX, TOOK_THE_MOUSE_SHARE * self._window_width)

    def _require_still_mouse(self):
        self._mouse_must_settle = True
        self._settling_since = None

    def _mouse_has_settled(self):
        """True once the mouse has been left alone for a moment. Always true if the check is off."""
        now = self._pointer_now()
        if now is None or not self._mouse_must_settle:
            return True

        if self._settling_since is None or _far_apart(now, self._settling_at, POINTER_MOVED_PX):
            self._settling_at = now
            self._settling_since = self._clock()
            return False
        if self._clock() - self._settling_since < STILL_BEFORE_START_SEC:
            return False

        self._pointer = now
        self._mouse_must_settle = False
        return True

    def _window_moved(self, region):
        """Whether the game window is no longer where it was when the splash was seen there."""
        if self._window.capture_region() == region:
            return False
        self.interrupted_by = 'the game window moved'
        self._log('The game window moved, so that click was skipped.')
        return True

    def _record_click(self, x, y, practice):
        if self._on_click is None:
            return
        try:
            self._on_click(x, y, practice)
        except Exception as error:  # keeping a record must never get in the way of fishing or stopping
            self._log(f'Could not save a picture of that click ({error}).')

    # ----- waiting and acting -----

    def _wait_until_ready(self):
        """Block until input may be sent. Returns False once the bot should shut down."""
        announced = False
        practice = self._practice
        waiting_for_mouse_since = None
        waiting_since = self._clock()

        while not self._stopped():
            if not self._window.exists():
                self.stop('Stopped: the game was closed.')
                return False

            if self._paused.is_set():
                self.state = PAUSED
                waiting_for_mouse_since = None
                self._idle(POLL_INTERVAL_SEC)
                continue

            if self._bring_game_forward:
                self._bring_game_forward = False
                if not practice and not self._window.is_foreground():
                    self._send(self._window.focus)
                    self._idle(POLL_INTERVAL_SEC * 3)  # coming forward takes a moment
                    continue

            if self._window.is_foreground() and self._window.capture_region() is not None:
                # In practice mode the user is playing, so the mouse is theirs throughout.
                if practice or self._mouse_has_settled():
                    self.state = PRACTICE if practice else FISHING
                    return True
                self.state, self.waiting_for = WAITING, 'mouse'
                if waiting_for_mouse_since is None:
                    waiting_for_mouse_since = self._clock()
                elif waiting_for_mouse_since is not False and self._clock() - waiting_for_mouse_since >= MENTION_MOUSE_AFTER_SEC:
                    self._log('Waiting for you to let go of the mouse.')
                    waiting_for_mouse_since = False  # said once
            else:
                self.state, self.waiting_for = WAITING, 'game'
                self._require_still_mouse()
                waiting_for_mouse_since = None
                if not announced:
                    self._log('Waiting for the game to be the window in front. Nothing is pressed until it is.')
                    announced = True

            if self._single_attempt and self._clock() - waiting_since >= SINGLE_ATTEMPT_WAIT_SEC:
                self._end_single_attempt('interrupted', 'the game never became the window in front' if self.waiting_for == 'game'
                                         else 'the mouse was never left alone')
                return False

            self._idle(POLL_INTERVAL_SEC)

        return False

    def _can_act(self):
        # The slow question first and the flags last: a stop or pause that arrives while the system
        # is being asked about the window is then still seen.
        in_front = self._window.is_foreground()
        return in_front and not self._stopped() and not self._paused.is_set()

    def _press(self, key):
        if self._user_took_the_mouse() or not self._can_act():
            return False
        return self._send(lambda: self._controls.press(key))

    def _sleep(self, seconds):
        """Sleep in short slices so that stopping, and the time limit, take effect quickly."""
        deadline = self._clock() + seconds

        while not self._stopped():
            remaining = deadline - self._clock()
            if remaining <= 0:
                break
            self._idle(min(remaining, POLL_INTERVAL_SEC))

    def _apply_lure_if_due(self):
        settings = self._settings
        if not (settings.lure_enabled and settings.lure_key):
            return

        now = self._clock()
        if self._last_lure is not None and now - self._last_lure <= settings.lure_minutes * 60:
            return

        if self._press(settings.lure_key):
            self._last_lure = now
            self._log(f'Put on a lure. The next one is due in {settings.lure_minutes} minutes.')
            self._sleep(LURE_APPLY_WAIT_SEC)

    def _picture_is_not_of_the_game(self):
        """Asked right after a picture was taken: did the game lose the front while it was being taken?

        If so the picture may show whatever took its place. It is thrown away unseen: not acted on,
        not shown and not kept for a report.
        """
        if self._window.is_foreground():
            return False
        forget = getattr(self._vision, 'forget_last', None)
        if forget is not None:
            forget()
        return True

    def _look_before_cast(self):
        """Let the vision see the water as it is before the bobber lands, if it wants to."""
        before_cast = getattr(self._vision, 'before_cast', None)
        if before_cast is None:
            return
        for picture in range(PICTURES_BEFORE_CAST):
            region = self._window.capture_region() if self._can_act() else None
            if region is None:
                return
            sighting = before_cast(region)
            if self._picture_is_not_of_the_game():
                return
            if sighting is not None:
                # For the report: these belong to the cast that is about to be made, before its start.
                self._pass_on_look(self.stats.casts + 1, (picture - PICTURES_BEFORE_CAST) * BEFORE_CAST_GAP_SEC, sighting)
            self._sleep(BEFORE_CAST_GAP_SEC)

    def _interrupted(self, why):
        self.interrupted_by = self.interrupted_by or why
        return CastResult.INTERRUPTED

    def _why_it_cannot_act(self):
        if self._stop.is_set():
            return 'it was stopped'
        if self._paused.is_set():
            return self.interrupted_by or 'it was paused'
        return self.interrupted_by or 'the game was no longer the window in front'

    def _cast(self):
        self.interrupted_by = ''
        self._cast_was_made = False
        if self._recasting_too_often():
            return self._interrupted('casting kept getting interrupted')
        if self._single_attempt and self._cast_key_pressed:
            return self._interrupted('the one cast had already been made')  # never a second press, whatever led here
        self._look_before_cast()
        if not self._press(self._settings.fishing_key):
            return self._interrupted(self._why_it_cannot_act())
        self._cast_key_pressed = self._cast_was_made = True
        cast_made = getattr(self._vision, 'cast_started', None)
        if cast_made is not None:
            cast_made()

        cast_started = self._clock()
        self._cast_times.append(cast_started)
        self.stats.casts += 1
        self._log(f'Cast {self.stats.casts}. Waiting for a bite...')

        frame_interval = 1 / self._settings.checks_per_second
        deadline = cast_started + self._settings.cast_seconds
        mentioned_ignored = False
        self._best_this_cast = None
        self._sleep(SETTLE_AFTER_CAST_SEC)

        while self._clock() < deadline or self._bobber_still_out(deadline):
            frame_started = self._clock()
            if self._user_took_the_mouse():
                return self._interrupted('the mouse was moved')
            if not self._can_act():
                self._say_if_not_in_front('so that cast was dropped')
                return self._interrupted(self._why_it_cannot_act())

            # Read on every frame, so the window can be moved or resized while fishing.
            region = self._window.capture_region()
            if region is not None:
                self._window_width = region['width']
            if region is None:
                # The system could not say where the window is. That can last a moment while the game
                # is still in front, so skip this look rather than give up the cast. Nothing is sent
                # without a successful look.
                self._sleep(frame_interval)
                continue

            position = self._vision.find_splash(region)
            if self._picture_is_not_of_the_game():
                self._say_if_not_in_front('so that cast was dropped')
                return self._interrupted(self._why_it_cannot_act())
            if self._screen_is_blank():
                return self._interrupted('the game screen went black')
            self._note_look(self._clock() - cast_started)

            if getattr(self._vision, 'cast_is_over', False):
                break  # the bobber has been pulled in, so nothing can bite on this cast any more

            ignored = getattr(getattr(self._vision, 'last', None), 'note', '')
            if ignored and not mentioned_ignored:
                self._log(f'Ignored something that looked like a bite ({ignored}).')
                mentioned_ignored = True

            if position is not None:
                spot = (position[0] - region['left'], position[1] - region['top'])
                if self._not_a_plausible_catch(self._clock() - cast_started, spot, region['width']):
                    return self._interrupted('a safeguard stopped it')
                if self._loot(position[0], position[1], region):
                    return CastResult.CLICKED
                return self._interrupted(self._why_it_cannot_act())

            # Looking a few times a second is enough to catch the splash and leaves the CPU mostly idle.
            self._sleep(frame_interval - (self._clock() - frame_started))

        if self._stopped():
            return self._interrupted('it was stopped')
        return CastResult.MISSED

    def _bobber_still_out(self, deadline):
        """Past the wait that was set: is the bobber still floating, so that a bite can still come?"""
        return (self._clock() < deadline + LONGEST_EXTRA_WAIT_SEC and not self._stopped()
                and bool(getattr(self._vision, 'bobber_still_out', False)))

    def _note_look(self, seconds_since_cast):
        """Remember the vision model's best score of this cast, and pass the look on for the report."""
        sighting = getattr(self._vision, 'last', None)
        score = getattr(getattr(sighting, 'detection', None), 'score', None)
        if score is None:
            return
        if self._best_this_cast is None or score > self._best_this_cast:
            self._best_this_cast = score
        self._pass_on_look(self.stats.casts, seconds_since_cast, sighting)

    def _pass_on_look(self, cast, seconds, sighting):
        if self._on_look is None:
            return
        try:
            self._on_look(cast, seconds, sighting)
        except Exception as error:  # keeping a record must never get in the way of fishing
            self._log(f'Could not keep a record of that look ({error}).')
            self._on_look = None

    def _why_no_bite(self):
        """The line for a cast that ended without a click, with the reason when there is one to give."""
        self.why_no_bite = ''
        explain = getattr(self._vision, 'why_no_bite', None)
        if explain is not None:
            # The vision knows both ways it looked: by the splash's look and by the bobber's movement.
            self.why_no_bite = explain(self._best_this_cast)
        elif self._best_this_cast is not None:
            scored, needed = round(self._best_this_cast * 100), round(self._settings.confidence * 100)
            if scored < 5:
                self.why_no_bite = 'It saw nothing that looked like one.'
            elif scored < needed:
                self.why_no_bite = f'The closest thing it saw scored {scored}%, and it needs {needed}%.'
            # Otherwise it scored enough and was held back for a reason it has already given.
        return f'No bite seen on that cast. {self.why_no_bite}'.strip()

    def _say_if_not_in_front(self, consequence):
        """Nothing is skipped in silence: if the game lost the front on its own, say what that cost."""
        if not self._stop.is_set() and not self._paused.is_set():
            self._log(f'The game was no longer the window in front, {consequence}.')

    def _click_is_off(self, region):
        if self._window_moved(region) or self._user_took_the_mouse():
            return True
        if not self._can_act():
            self._say_if_not_in_front('so that click was skipped')
            return True
        return False

    def _pointer_missed(self, x, y):
        """Whether the pointer is somewhere else right after the bot moved it onto the bobber.

        Either the person moved the mouse meanwhile, or something is holding the pointer. The bot
        cannot tell which, so it lets go rather than push against a hand, and says both.
        """
        landed = self._pointer_now()
        if landed is None or not _far_apart(landed, (x, y), self._took_the_mouse_distance()):
            return False
        self._pointer = landed
        self.interrupted_by = 'the mouse pointer did not end up on the bobber'
        why = ('the mouse pointer did not end up on the bobber. Either you moved the mouse, '
               'or something is holding the pointer in place.')
        self._let_go(f'Paused: {why} Press Resume when you are ready.', f'Stopped: {why}')
        return True

    def _how_it_was_spotted(self):
        """Which way the bite that is about to be clicked was spotted, and that way's own measurement.

        The two measurements are different things and neither is a probability: the vision model
        gives a score, and movement is given as a multiple of what counts as a bite.
        """
        sighting = getattr(self._vision, 'last', None)
        by = getattr(sighting, 'by', '')
        if by == 'movement':
            strength = getattr(getattr(sighting, 'movement', None), 'strength', None)
            return by, '' if strength is None else f' by movement ({strength:.1f} times what a bite takes)'
        if by == 'look':
            score = getattr(getattr(sighting, 'detection', None), 'score', None)
            return by, '' if score is None else f' by its look (score {round(score * 100)}%)'
        return '', ''

    # Right click on the bobber to loot the fish, player must enable automatic looting
    def _loot(self, x, y, region):
        by, how = self._how_it_was_spotted()
        self._sleep(random.random())
        if self._click_is_off(region):
            return False
        if not self._send(lambda: self._controls.moveTo(x, y, random.uniform(0.1, 0.3))):
            return False
        if self._pointer_missed(x, y):
            return False
        self._expect_pointer_at(x, y)

        self._sleep(random.random())
        # The last look before the click, slowest question first: is the window still where the
        # splash was seen, is the mouse still where the bot left it, and has nobody stopped or paused.
        if self._click_is_off(region):
            return False
        # Click at the splash itself rather than wherever the pointer is.
        if not self._send(lambda: self._controls.click(x=x, y=y, button='right')):
            return False
        self._expect_pointer_at(x, y)

        self.stats.clicks += 1
        self.stats.misses_in_a_row = 0
        if by == 'look':
            self.stats.by_look += 1
        elif by == 'movement':
            self.stats.by_movement += 1
        self._log(f'Saw a bite{how} and clicked the bobber (click {self.stats.clicks}).')
        self._record_click(x, y, practice=False)
        return True
