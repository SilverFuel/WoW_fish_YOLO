"""Runs the fishing loop on a background thread and reports on it.

This is what the web interface and the console mode talk to: start, pause, stop, the current
state and statistics, a log, and a picture of what the bot last saw.

Three things are arranged here rather than in the loop itself:

- The stop and pause keys are listened for from the moment a session is asked for, before the
  vision model and the controls are loaded, so a stop is never missed while it is getting ready.
- A picture of the screen is only taken while the game is known to be the window in front. That is
  checked again right before and right after it is taken, and a picture is thrown away if not.
- Each start is a session with its own name. What is kept for a report belongs to one session.
"""
from __future__ import annotations

import collections
import secrets
import threading
import time
import traceback
from dataclasses import asdict, replace
from pathlib import Path

from fishbot import __version__, keys, report
from fishbot.engine import FishingBot, Stats, StopRequest
from fishbot.platforms import GameWindowNotFound
from fishbot.settings import LABELS, RANGES, Settings, is_this_computer, other_computer, problems_before_start
from fishbot.vision import Vision, looks_blank, render_preview

HOTKEY_POLL_SEC = 0.03
FOCUS_WAIT_SEC = 3.0
MEASURE_SECONDS = 5     # how long the page's speed measurement fishes at the asked rate
MEASURE_REPEATS = 10    # and how often it times each step; tools/benchmark.py measures longer
FOCUS_SETTLE_SEC = 0.6
LOG_LINES = 300
CLICKS_KEPT = 6
GAME_STATUS_EVERY_SEC = 3.0  # how often the page's "is the game open" line asks the system again
DEFAULT_MODEL = Path(__file__).resolve().parent.parent / 'models' / 'splash.onnx'

NO_PICTURE_NOT_IN_FRONT = ('The game did not come to the front, so no picture was taken. '
                           'Click on the game, then try again.')


class Session:
    """One press of Start, Practice or the test cast, from the moment it was asked for."""

    def __init__(self, kind, limit_minutes=0, keys=None):
        self.kind = kind  # 'fishing', 'practice' or 'test'
        self.limit_minutes = limit_minutes
        self.keys = keys or {}  # the stop and pause keys this session listens for, whatever is saved later
        self.id = f'{time.strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(2)}'
        self.started = time.time()
        self.started_at = time.monotonic()  # where the time limit counts from
        self.stop = StopRequest()           # can be asked before the fishing loop exists
        self.finished = threading.Event()


class BotService:
    def __init__(self, platform, store, model_path=None):
        self.platform = platform
        self.store = store
        self._model_path = Path(model_path) if model_path is not None else DEFAULT_MODEL
        self._lock = threading.RLock()
        self._load_lock = threading.Lock()  # separate, so a slow load never blocks status requests
        self._thread = None
        self._bot = None
        self._window = None
        self._session = None
        self._starting = False
        self._pause_while_starting = False
        self._checking = False
        self._measuring = False
        self._check_stopped = threading.Event()
        self._detector = None
        self._detector_threads = None
        self._last_inference_ms = 0.0
        self._controls = None
        self._grabber = platform.create_grabber()
        self._vision = None
        self._still = None      # the last picture of the last session or check, as a small JPEG
        self._preview_id = 0
        self._log = collections.deque(maxlen=LOG_LINES)
        self._log_id = 0
        self._last_stats = Stats()
        self._last_elapsed = 0.0
        self._message = ''
        self._practice = False
        self._test, self._test_result = False, ''
        self._method = ''       # how the current or last session spots a bite
        self._recorder = report.CastRecorder()
        self._stopped_by_safeguard = False
        self._clicks = collections.deque(maxlen=CLICKS_KEPT)  # what was clicked, newest last
        self._click_id = 0
        self._hotkeys_problem = ''
        self._game_status = None
        self._game_status_at = 0.0

    # ----- log -----

    def log(self, message, level='info'):
        with self._lock:
            self._log_id += 1
            session = self._session.id if self._session is not None else ''
            self._log.append({'id': self._log_id, 'time': time.time(), 'level': level, 'message': message, 'session': session})
        print(message, flush=True)

    # ----- control -----

    @property
    def running(self):
        thread = self._thread
        return self._starting or (thread is not None and thread.is_alive())

    def start(self, practice=False, test=False):
        """Start fishing. Returns a list of problems; empty means it started.

        ``practice`` only watches. ``test`` is one real cast: it presses the fishing key once at
        most, clicks the bobber if it sees a bite, stops, and hands the front back to the window
        it was started from.
        """
        with self._lock:
            if self.running:
                return ['It is already running.']
            if self._measuring:
                return ['It is measuring the speed. Try again when that is done, or press Stop to end it.']
            if self._checking:
                return ['It is checking your game. Try again in a moment.']

            settings = self.store.settings
            if test:
                # One cast, no lure, no limits of its own: the loop itself ends after the one attempt.
                settings = replace(settings, lure_enabled=False, stop_after_minutes=0, stop_after_clicks=0, stop_after_misses=0)
            # Practice presses nothing, so it needs no keys.
            problems = [] if practice else problems_before_start(settings)
            if problems:
                return problems

            # Practice has no cast of its own to find a bobber after, so it goes by look only.
            method = 'look' if practice else settings.spot_bites_by
            if method != 'movement' and not self._model_path.is_file():
                return [f'The vision model file is missing ({self._model_path.name}). Get the project folder again, or choose '
                        '"By movement" under Detection, which does not need it.']

            try:
                window = self.platform.find_game_window()
            except GameWindowNotFound as error:
                return [str(error)]

            missing = self.platform.permission_problems()
            if missing:
                return missing

            session = Session('practice' if practice else 'test' if test else 'fishing', settings.stop_after_minutes,
                              {'stop': settings.stop_hotkey, 'pause': settings.pause_hotkey})
            self._session, self._window = session, window
            self._starting = True
            self._pause_while_starting = False
            self._message = ''
            self._stopped_by_safeguard = False
            self._practice = practice
            self._test, self._test_result = test, ''
            self._method = method
            self._hotkeys_problem = ''
            self._last_stats, self._last_elapsed = Stats(), 0.0
            # A new session starts clean: nothing an earlier one saw is shown or kept alongside it.
            self._clicks.clear()
            self._still = None
            self._preview_id += 1
            self._recorder.start_session(session.id)

            came_from = self._front_window() if test else None
            # The stop and pause keys first, so they already work while everything else is loading.
            self._listen_for_keys(session.finished, {
                settings.stop_hotkey: lambda: self.stop(f'Stopped with {settings.stop_hotkey.upper()}.'),
                settings.pause_hotkey: self.toggle_pause})
            self._thread = threading.Thread(target=self._run, args=(settings, window, session, method, came_from),
                                            name='fishing', daemon=True)
            self._thread.start()
            return []

    def stop(self, reason='Stopped.'):
        """Stop whatever is going on: a session in any state, also one that is still getting ready,
        or a check of the game. Safe to call at any time and from any thread."""
        with self._lock:
            session, bot, active = self._session, self._bot, self.running
        self._check_stopped.set()
        if session is not None and active:
            session.stop.ask(reason, by_user=True)  # kept even though the fishing loop may not exist yet
        if bot is not None:
            bot.stop(reason, by_user=True)  # also waits for an input that is already on its way

    def set_paused(self, paused):
        with self._lock:
            bot = self._bot
            if bot is None and self._starting:
                # The loop does not exist yet; it must not start casting against a pause already asked for.
                self._pause_while_starting = paused
        if bot is not None:
            bot.set_paused(paused)

    def toggle_pause(self):
        """The pause key. While it is still getting ready, the press is remembered for when it is."""
        with self._lock:
            bot = self._bot
            if bot is None:
                if self._starting:
                    self._pause_while_starting = not self._pause_while_starting
                    self.log('It will start paused. Press the pause key again, or Resume, to let it go on.'
                             if self._pause_while_starting else 'It will start as usual.')
                return
        bot.toggle_pause()

    def wait(self, timeout=None):
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def shutdown(self):
        self.stop('Stopped: the app is closing.')
        self.wait(5)
        self._release_detector()

    # ----- the parts that are loaded only when they are needed -----

    def _detector_for(self, threads):
        """The vision model, loaded now if it is not already. Only sessions that go by look ask for it.

        Once loaded it is kept for the next session that needs it. Letting go of it after every
        session and loading it again was measured (tools/benchmark.py --cycles 30): each later Start
        took about 0.2 s longer, and after a dozen sessions the app held about 100 MB more than if it
        had simply kept the model, because memory that is given back in pieces is not all reused.
        """
        with self._load_lock:
            if self._detector is None or self._detector_threads != threads:
                from fishbot.detector import SplashDetector  # here, so going by movement never loads its library
                self._detector = SplashDetector(self._model_path, threads)
                self._detector_threads = threads
            return self._detector

    def _release_detector(self):
        """Let go of the vision model. Done when a session or a check goes by movement alone, which
        does not need it, and when the app closes."""
        with self._load_lock:
            if self._detector is not None:
                self._last_inference_ms = self._detector.last_inference_ms
            self._detector = None
            self._detector_threads = None

    def _controls_once(self):
        with self._load_lock:
            if self._controls is None:
                self._controls = self.platform.create_controls()
            return self._controls

    # ----- the stop and pause keys -----

    def _listen_for_keys(self, finished, actions):
        threading.Thread(target=self._watch_hotkeys, args=(finished, actions), name='hotkeys', daemon=True).start()

    def _watch_hotkeys(self, finished, actions):
        """Poll the hotkeys until ``finished``. Polling needs no keyboard hook.

        If the keys cannot be read here, that is said on the page for as long as the session runs,
        not only in the log: the person has to know that the buttons are their way to stop.
        """
        was_down = dict.fromkeys(actions, False)
        while True:
            for name, action in actions.items():
                try:
                    down = self.platform.key_is_down(name)
                except Exception as error:
                    problem = (f'The pause and stop keys are not working here ({error}). '
                               'Use the Pause and Stop buttons on the page.')
                    self.log(problem, 'warning')  # first, so the page never shows the one without the other
                    with self._lock:
                        self._hotkeys_problem = problem
                    return
                if down and not was_down[name]:
                    try:
                        action()
                    except Exception:  # one failed action must not end the listening
                        traceback.print_exc()
                was_down[name] = down
            if finished.wait(HOTKEY_POLL_SEC):
                return

    # ----- a session -----

    def _run(self, settings, window, session, method, hand_back_to=None):
        bot, vision = None, None
        practice, test = session.kind == 'practice', session.kind == 'test'
        try:
            # Nothing is loaded for a session that was already stopped while it was waiting its turn.
            detector = None
            if method == 'movement':
                self._release_detector()    # not needed, so not kept from an earlier session either
            elif not session.stop.is_set():
                detector = self._detector_for(settings.cpu_threads)
            # Practice sends nothing, so it never needs the keyboard and the mouse.
            controls = None if practice or session.stop.is_set() else self._controls_once()

            if not session.stop.is_set():
                vision = Vision(detector, self._grabber, settings.confidence, settings.scan_area, spot_bites_by=method)
                bot = FishingBot(settings, window, vision, controls, log=self.log,
                                 on_click=lambda x, y, practised: self._remember_click(vision, x, y, practised),
                                 practice=practice, on_look=self._recorder.look, stop_if_mouse_moves=test,
                                 single_attempt=test, stop_request=session.stop, started_at=session.started_at)
            with self._lock:
                self._bot, self._vision = bot, vision
                self._starting = False
                if bot is not None and self._pause_while_starting:
                    bot.set_paused(True)

            if bot is not None:
                if test:
                    self.log('Test cast: it casts once, clicks the bobber if it sees a bite, then stops.')
                elif self.platform.SYSTEM == 'demo':
                    self.log('Started. This is the pretend game, so use the buttons on this page to pause and stop.')
                elif not practice:
                    self.log(f'Started. In the game, {settings.pause_hotkey.upper()} pauses and {settings.stop_hotkey.upper()} stops.')
                bot.run()
            message, level = session.stop.reason or 'Stopped.', 'info'
        except Exception as error:  # the loop must never take the app down with it
            if type(error).__name__ == 'FailSafeException':
                message, level = 'Stopped because the mouse went into a corner of the screen.', 'info'
            else:
                traceback.print_exc()
                message, level = f'Stopped because something went wrong: {error}', 'error'
        finally:
            session.finished.set()
            self._release_capture()

        with self._lock:
            if bot is not None:
                self._last_stats = bot.stats
                self._last_elapsed = bot.elapsed_seconds()
                self._stopped_by_safeguard = bot.stopped_by_safeguard
                if vision.last is not None:
                    # Keep the small picture, not the full-size one it was drawn from.
                    self._still = render_preview(vision.last)
                    self._preview_id += 1
            if test:
                # How the one attempt ended. Only the loop can say that it clicked or saw nothing.
                self._test_result = (bot.attempt_outcome if bot is not None and level != 'error' else '') or 'stopped'
                if self._test_result != 'stopped':
                    self._stopped_by_safeguard = False  # a test that ends is not an alarm
            self._bot, self._vision = None, None
            self._starting = False
            self._message = message
        self.log(message, level)
        if not session.stop.by_user:
            # After a stop the person asked for, nothing more is done, not even switching windows back.
            self._hand_back(hand_back_to)

    def _release_capture(self):
        """Each session and each check runs on its own thread, and screen capture handles belong to a thread."""
        close = getattr(self._grabber, 'close', None)
        if close is not None:
            close()

    def _front_window(self):
        """What the person has in front right now, normally this page, so it can be handed back."""
        try:
            return self.platform.front_window()
        except Exception:
            traceback.print_exc()
            return None

    def _hand_back(self, window):
        """Bring the person's own window back after the game was brought forward for them."""
        if window is None:
            return
        try:
            self.platform.bring_to_front(window)
        except Exception:
            traceback.print_exc()

    def _remember_click(self, vision, x, y, practice):
        """Keep the picture the bot acted on, so a wrong click can be looked at afterwards.

        With it goes how the bite was spotted and that way's own measurement: the vision model's
        score, or how strong the movement was against what counts as a bite. They are different
        things, and neither is the chance that a fish was there.
        """
        sighting = vision.last
        if sighting is None:
            return
        picture = render_preview(sighting)
        by = sighting.by or 'look'
        movement = sighting.movement
        with self._lock:
            self._click_id += 1
            self._clicks.append({
                'id': self._click_id, 'time': time.time(), 'x': x, 'y': y, 'practice': practice, 'by': by,
                'score': round(float(sighting.detection.score), 3) if by == 'look' else None,
                'strength': round(float(movement.strength), 2) if by == 'movement' and movement is not None else None,
                'session': self._session.id if self._session is not None else '', 'picture': picture})

    def click_jpeg(self, click_id):
        with self._lock:
            for click in self._clicks:
                if click['id'] == click_id:
                    return click['picture']
        return None

    # ----- setup check and preview -----

    def measure_speed(self, seconds=MEASURE_SECONDS, repeats=MEASURE_REPEATS):
        """How long one look takes on this computer, with your settings, at the size of your game window.

        The pictures are made up: nothing is captured, pressed or clicked, and the game is left alone.
        Refused while it fishes, because the two would slow each other down. Stop ends it early.
        """
        with self._lock:
            if self.running:
                return {'ok': False, 'lines': ['Stop it first. Measuring while it fishes would slow the fishing down, '
                                               'and the numbers would be wrong.']}
            if self._checking or self._measuring:
                return {'ok': False, 'lines': ['It is busy with another check. Try again in a moment.']}
            self._measuring = True
            self._check_stopped.clear()
            settings = self.store.settings
        try:
            if settings.spot_bites_by != 'movement' and not self._model_path.is_file():
                return {'ok': False, 'lines': [f'The vision model is missing ({self._model_path.name}). Download the app again, '
                                               'or choose "By movement" under Detection, which does not need it.']}
            from fishbot import benchmark

            (width, height), where = self._game_size()
            result = benchmark.run(width, height, mode=settings.spot_bites_by, seconds=seconds, repeats=repeats,
                                   looks_per_second=settings.checks_per_second, threads=settings.cpu_threads,
                                   scan_area=settings.scan_area, model_path=self._model_path,
                                   stop=self._check_stopped.is_set)
            lines = [where] + benchmark.summary(result)
            if result['stopped_early']:
                lines.insert(0, 'The measurement was stopped early, so these numbers are rough.')
            return {'ok': True, 'lines': lines, 'result': result}
        except Exception as error:  # a measurement that fails must never take the app down with it
            return {'ok': False, 'lines': [f'The speed could not be measured ({type(error).__name__}: {error}).']}
        finally:
            with self._lock:
                self._measuring = False

    def _game_size(self):
        """The size of the game window to measure for, and a sentence saying where that size came from."""
        try:
            region = self.platform.find_game_window().capture_region()
            width, height = int(region['width']), int(region['height'])
            if width >= 160 and height >= 120:
                return (width, height), f'Measured for your game window as it is now: {width} x {height}.'
        except Exception:
            pass
        return (1920, 1080), ('The game window was not found, so this was measured for a window of 1920 x 1080. '
                              'Start the game and measure again to get the numbers for your own.')

    def check_setup(self):
        """Bring the game to the front, take one look and describe what was found."""
        with self._lock:
            if self.running:
                return {'ok': False, 'message': 'It is running, so the picture updates by itself.'}
            if self._measuring:
                return {'ok': False, 'message': 'It is measuring the speed. Try again when that is done.'}
            if self._checking:
                return {'ok': False, 'message': 'It is already checking your game.'}
            self._checking = True
            self._check_stopped.clear()
            # Whatever an earlier look left is not shown as the result of this one.
            self._still = None
            self._preview_id += 1

        finished = threading.Event()
        try:
            try:
                window = self.platform.find_game_window()
            except GameWindowNotFound as error:
                return {'ok': False, 'message': str(error)}

            missing = self.platform.permission_problems()
            if missing:
                return {'ok': False, 'message': ' '.join(missing)}

            came_from = self._front_window()
            # The stop key works during a check as well: it ends it before a picture is taken.
            self._listen_for_keys(finished, {self.store.settings.stop_hotkey: self._check_stopped.set})
            try:
                return self._look_once(window)
            finally:
                self._release_capture()
                if not self._check_stopped.is_set():
                    self._hand_back(came_from)
        finally:
            finished.set()
            with self._lock:
                self._checking = False

    def _look_once(self, window):
        stopped = {'ok': False, 'stopped': True, 'message': 'The check was stopped. No picture was taken.'}
        window.focus()
        deadline = time.monotonic() + FOCUS_WAIT_SEC
        while not window.is_foreground() and time.monotonic() < deadline and not self._check_stopped.is_set():
            time.sleep(0.1)
        if self._check_stopped.is_set():
            return stopped
        if not window.is_foreground():
            # Whatever is in front now is not the game, and it is nobody's business what it is.
            return {'ok': False, 'in_front': False, 'message': NO_PICTURE_NOT_IN_FRONT}
        if self.platform.SYSTEM != 'demo':
            self._check_stopped.wait(FOCUS_SETTLE_SEC)
            if self._check_stopped.is_set():
                return stopped

        region = window.capture_region()
        if region is None:
            return {'ok': False, 'message': 'The game is minimised or on another desktop. Bring it back and try again.'}

        settings = self.store.settings
        by_look = settings.spot_bites_by != 'movement' and self._model_path.is_file()
        try:
            if settings.spot_bites_by == 'movement':
                self._release_detector()
            detector = self._detector_for(settings.cpu_threads) if by_look else None
            vision = Vision(detector, self._grabber, settings.confidence, settings.scan_area,
                            spot_bites_by='look' if by_look else 'movement')
            # The last moment before the picture: is the game still the window in front?
            if self._check_stopped.is_set():
                return stopped
            if not window.is_foreground():
                return {'ok': False, 'in_front': False, 'message': NO_PICTURE_NOT_IN_FRONT}
            sighting = vision.survey(region)
        except Exception as error:
            traceback.print_exc()
            return {'ok': False, 'message': f'It could not take a picture of the screen: {error}'}

        # And right after it: if the game lost the front or moved meanwhile, the picture may show
        # something else, so it is thrown away without being looked at, shown or kept.
        if not window.is_foreground() or window.capture_region() != region:
            del sighting
            vision.forget_last()
            return {'ok': False, 'in_front': False,
                    'message': 'Something else came to the front while the picture was being taken, so it was thrown away. '
                               'Click on the game, then try again.'}

        blank = looks_blank(sighting.frame)
        with self._lock:
            self._still = render_preview(sighting)
            self._preview_id += 1

        if blank:
            message = 'The picture is black, so it cannot see the game. Is the game covered up, or on a screen that is off?'
        else:
            message = ('This is what it sees.' if settings.scan_area == 'full'
                       else 'This is what it sees. The bobber has to land inside the blue box.')

        return {'ok': not blank, 'message': message, 'in_front': True, 'blank': blank,
                'width': region['width'], 'height': region['height'],
                'best_score': round(float(sighting.detection.score), 3) if by_look else None,
                'inference_ms': round(detector.last_inference_ms) if by_look else None}

    def preview_jpeg(self):
        """The most recent look at the game as a JPEG, or None if there is none to show."""
        vision = self._vision
        if vision is not None:
            sighting = vision.last
            if sighting is not None:
                return render_preview(sighting)
            if self.running:
                return None  # the last picture was thrown away, or none has been taken yet
        return self._still

    # ----- the report, and what is kept for it -----

    def _report_parts(self):
        try:
            facts = list(self.platform.facts())
        except Exception as error:
            traceback.print_exc()
            facts = [f'The facts about this computer could not be read ({type(error).__name__}: {error}).']

        snapshot = self.snapshot()
        with self._lock:
            session = self._session.id if self._session is not None else ''
            clicks = [(self._click_name(click), click['picture']) for click in self._clicks if click['session'] == session]
            # The lines of this session, and whatever was said after it ended.
            first = next((entry['id'] for entry in self._log if entry['session'] == session), 0) if session else 0
            log = [entry for entry in self._log if entry['id'] >= first]
            still = self._still
        state = {'state': snapshot['state'], 'message': snapshot['message'], 'practice': snapshot['practice'],
                 'test cast': snapshot['test'], 'test cast result': snapshot['test_result'],
                 'waiting for': snapshot['waiting_for'], 'stopped itself': snapshot['stopped_by_safeguard'],
                 'spots a bite by': snapshot['session']['method'],
                 **{name: value for name, value in snapshot['stats'].items()},
                 'whether a click caught a fish': 'not known: the app cannot see that'}
        return {'version': __version__, 'system_facts': facts, 'settings': snapshot['settings'], 'state': state, 'log': log,
                'casts': self._recorder.casts(), 'session': session}, clicks, still

    @staticmethod
    def _click_name(click):
        measure = (f'look-score-{round(click["score"] * 100)}' if click['by'] == 'look' and click['score'] is not None
                   else f'movement-{click["strength"]:.1f}x' if click['strength'] is not None else click['by'])
        return f'click-{click["id"]:03d}-{"practice-" if click["practice"] else ""}{measure}'

    def report_preview(self):
        """What a report would hold, for the person to read before they save it."""
        parts, clicks, still = self._report_parts()
        return {'text': report.text(**parts), 'pictures': report.pictures_in(parts['casts'], clicks, still),
                'what_pictures_show': report.WHAT_PICTURES_SHOW, 'session': parts['session']}

    def report_zip(self, include_pictures=False):
        """Everything needed to see why it does not work on this computer, as one ZIP file.
        Text only, unless the person chose to include pictures of the game."""
        parts, clicks, still = self._report_parts()
        return report.build(clicks=clicks, last_picture=still, include_pictures=include_pictures, **parts)

    def erase_history(self):
        """Forget everything kept for a report: the recorded casts, the pictures of clicks, the last
        picture and the log. A running session carries on and keeps recording from here."""
        with self._lock:
            self._recorder.erase()
            self._clicks.clear()
            self._still = None
            self._preview_id += 1
            self._log.clear()
        self.log('The diagnostic history was erased.')
        return {'erased': True}

    # ----- reporting -----

    def _game(self):
        """Whether the game is open and in front, for the page. Asked of the system only now and then."""
        if self.platform.SYSTEM == 'demo':
            return {'state': 'front', 'label': 'Pretend game'}
        now = time.monotonic()
        if self._game_status is not None and now - self._game_status_at < GAME_STATUS_EVERY_SEC:
            return self._game_status
        try:
            window = self._window if self.running and self._window is not None else self.platform.find_game_window()
            if not window.exists():
                status = {'state': 'closed', 'label': 'Not open'}
            elif window.is_foreground():
                status = {'state': 'front', 'label': 'Open and in front'}
            else:
                status = {'state': 'open', 'label': 'Open, not in front'}
        except GameWindowNotFound:
            status = {'state': 'closed', 'label': 'Not open'}
        except Exception as error:
            status = {'state': 'unknown', 'label': f'Could not be checked ({type(error).__name__})'}
        self._game_status, self._game_status_at = status, now
        return status

    def snapshot(self, since=0):
        game = self._game()  # asked outside the lock: the system can take a moment to answer
        with self._lock:
            bot, vision, session = self._bot, self._vision, self._session
            settings = self.store.settings

            if bot is not None:
                state, stats, elapsed = bot.state, bot.stats, bot.elapsed_seconds()
            elif self._starting:
                state, stats, elapsed = 'starting', self._last_stats, time.monotonic() - session.started_at
            else:
                state, stats, elapsed = 'idle', self._last_stats, self._last_elapsed
            # The time limit counts from the moment the session was asked for, through pauses and waits.
            limit = session.limit_minutes if session is not None else 0
            left = max(0.0, limit * 60 - elapsed) if limit and self.running else None

            sighting = vision.last if vision is not None else None
            if vision is not None and self.running:
                # Each new frame is a new preview while the bot runs.
                preview = f'live-{vision.looks}' if sighting is not None else ''
            else:
                preview = f'still-{self._preview_id}' if self._still is not None else ''

            detector = self._detector
            inference_ms = detector.last_inference_ms if detector is not None else self._last_inference_ms
            remote = other_computer(settings.assistant_url)
            return {
                'version': __version__,
                'state': state,
                'running': self.running,
                'checking': self._checking,
                'message': self._message,
                'practice': self._practice,  # the current or last session only watched
                'test': self._test,  # the current or last session was a single test cast
                'test_result': self._test_result,  # '', 'clicked', 'no_bite', 'interrupted' or 'stopped'
                'waiting_for': bot.waiting_for if bot is not None else '',
                # The last session ended because a safeguard stopped it, not because the user did.
                'stopped_by_safeguard': self._stopped_by_safeguard and bot is None,
                'session': {'id': session.id if session else '', 'kind': session.kind if session else '',
                            'started': session.started if session else None, 'method': self._method,
                            'limit_minutes': limit,
                            'seconds_left': None if left is None else round(left)},
                'game': game,
                # '' while the pause and stop keys can be read; otherwise why not, for as long as the session runs.
                'hotkeys_problem': self._hotkeys_problem if self.running else '',
                # The keys that stop and pause it right now: a running session keeps the ones it started with.
                'keys_in_use': (dict(session.keys) if self.running and session is not None
                                else {'stop': settings.stop_hotkey, 'pause': settings.pause_hotkey}),
                'clicks': [{name: value for name, value in click.items() if name != 'picture'}
                           for click in reversed(self._clicks)],
                'stats': dict(asdict(stats), elapsed_seconds=round(elapsed),
                              inference_ms=round(inference_ms),
                              best_score=(round(float(sighting.detection.score), 3)
                                          if sighting is not None and self._method != 'movement' else None)),
                'settings': settings.to_dict(),
                'defaults': Settings().to_dict(),
                'labels': dict(LABELS),
                'ranges': {name: list(limits) for name, limits in RANGES.items()},
                'profiles': self.store.profiles(),
                'has_backup': self.store.has_backup(),
                'notices': list(self.store.notices),
                'assistant': {'this_computer': is_this_computer(settings.assistant_url), 'other_computer': remote,
                              'allowed': bool(remote) and settings.assistant_remote_consent == remote},
                'problems': problems_before_start(settings),
                'platform': {'system': self.platform.SYSTEM, 'label': self.platform.LABEL,
                             'notes': list(self.platform.SETUP_NOTES)},
                'keys': keys.pressable_keys(self.platform.SYSTEM),
                'hotkeys': keys.HOTKEYS,
                'preview': preview,
                'log': [entry for entry in self._log if entry['id'] > since],
                'log_cursor': self._log_id,
            }
