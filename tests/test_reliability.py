"""Regression tests for the reliability defects found in the review of version 2.0.0.

Each group is one defect that was reproduced on the old code first. The loop is driven with
stand-ins and a clock that only moves when something sleeps, the service with the pretend game.
"""
import collections
import io
import threading
import time
import zipfile
from dataclasses import replace
from types import SimpleNamespace

import pytest

from fishbot import engine
from fishbot.engine import FishingBot, StopRequest
from fishbot.platforms import demo
from fishbot.service import BotService
from fishbot.settings import SettingsStore
from tests.test_engine import BASE, HANDS_OFF, REGION, SPLASH, WITH_LURE, FakeVision, Game
from tests.test_service import DemoPlatform, wait_for


class Window(demo.DemoWindow):
    """The pretend game's window, which can lose the front."""

    def __init__(self):
        self.foreground = True
        self.focus_calls = 0
        self.region_now = None
        self.on_is_foreground = lambda: None

    def is_foreground(self):
        self.on_is_foreground()
        return self.foreground

    def focus(self):
        self.focus_calls += 1

    def capture_region(self):
        return self.region_now or super().capture_region()


class Platform(DemoPlatform):
    def __init__(self, bite_after=(2.1, 2.3)):
        super().__init__(bite_after)
        self.window = Window()
        self.grabs = 0
        self.key_error = None
        self.key_looks = collections.Counter()   # how often the app looked at each key while it was held

    def find_game_window(self):
        return self.window

    def key_is_down(self, name):
        if self.key_error is not None:
            raise self.key_error
        down = name in self.keys_down
        self.key_looks[name] += down
        return down

    def create_grabber(self):
        platform, grabber = self, demo.DemoGrabber(self.game)

        class Counting:
            def grab(self, region):
                platform.grabs += 1
                return grabber.grab(region)

        return Counting()


@pytest.fixture
def platform():
    return Platform()


@pytest.fixture
def service(platform, tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', platform.SYSTEM)
    store.update({'fishing_key': 'f', 'checks_per_second': 15})
    service = BotService(platform, store)
    yield service
    service.shutdown()


def slow_to_load(platform):
    """Make loading the controls hang until the returned event is set, as a slow start-up does."""
    release = threading.Event()
    real = platform.create_controls

    def slow():
        release.wait(15)
        return real()

    platform.create_controls = slow
    return release


def presses(platform):
    return [event for event in platform.game.events if event[0] == 'press']


# ===== 1. The stop key during start-up =====

def test_the_stop_key_pressed_while_it_is_still_loading_stops_it_before_any_cast(service, platform):
    release = slow_to_load(platform)
    assert service.start() == []
    assert wait_for(lambda: service._load_lock.locked(), timeout=5)

    platform.keys_down = {'f9'}           # the real path: the key is seen by polling, not by calling stop()
    assert wait_for(lambda: service._session.stop.is_set(), timeout=3)
    platform.keys_down = set()
    release.set()

    assert wait_for(lambda: not service.running)
    assert platform.game.events == []
    assert service.snapshot()['message'] == 'Stopped with F9.'


def test_a_short_tap_of_the_stop_key_during_loading_is_enough(service, platform):
    import fishbot.service as service_module
    release = slow_to_load(platform)
    service.start()
    assert wait_for(lambda: service._load_lock.locked(), timeout=5)

    # A short tap: held only until the app has looked at the key twice, and let go well before loading ends.
    # It is counted in looks and not in seconds. Held for 0.12 seconds it was missed once on a Mac build
    # machine, which did not let the listener run for that long; that says how the machine keeps time, not
    # whether a tap that was seen is remembered.
    platform.keys_down = {'f9'}
    assert wait_for(lambda: platform.key_looks['f9'] >= 2, timeout=5)
    platform.keys_down = set()
    time.sleep(0.3)
    release.set()

    assert wait_for(lambda: not service.running)
    assert platform.game.events == []
    assert service_module.HOTKEY_POLL_SEC <= 0.05   # and the keys are looked at 20 times a second or more


def test_the_stop_key_is_listened_for_before_the_model_is_loaded(service, platform, monkeypatch):
    release, loading = threading.Event(), threading.Event()
    real = service._detector_for

    def slow_model(threads):
        loading.set()
        release.wait(15)
        return real(threads)

    monkeypatch.setattr(service, '_detector_for', slow_model)
    service.start()
    assert loading.wait(5)

    platform.keys_down = {'f9'}
    assert wait_for(lambda: service._session.stop.is_set(), timeout=3)
    release.set()

    assert wait_for(lambda: not service.running)
    assert platform.game.events == []


def test_the_pause_key_during_loading_makes_it_start_paused(service, platform):
    release = slow_to_load(platform)
    service.start()
    assert wait_for(lambda: service._load_lock.locked(), timeout=5)

    platform.keys_down = {'f8'}
    assert wait_for(lambda: service._pause_while_starting, timeout=3)
    platform.keys_down = set()
    release.set()

    assert wait_for(lambda: service.snapshot()['state'] == 'paused')
    time.sleep(1.0)
    assert platform.game.events == []


def test_a_stop_request_made_before_the_loop_exists_is_the_one_the_loop_obeys():
    # The request is one object shared by whoever asks and the loop, so there is nothing to hand over and lose.
    request = StopRequest()
    request.ask('Stopped with F9.', by_user=True)

    game = Game()
    bot = FishingBot(BASE, game.window, game.vision, game.controls, clock=game.clock, idle=game.clock.sleep,
                     log=game.messages.append, stop_request=request)
    bot.run()

    assert game.controls.events == [] and game.window.focus_calls == 0 and game.vision.frames == 0
    assert bot.stop_reason == 'Stopped with F9.'


def test_the_first_of_many_stop_requests_is_kept_whatever_thread_they_come_from():
    request = StopRequest()
    winners = []
    threads = [threading.Thread(target=lambda number=number: winners.append(number) if request.ask(f'reason {number}') else None)
               for number in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(winners) == 1 and request.reason == f'reason {winners[0]}'


def test_keys_that_cannot_be_read_are_said_on_the_page_not_only_in_the_log(service, platform):
    platform.key_error = OSError('no keyboard access')

    service.start()
    assert wait_for(lambda: service.snapshot()['hotkeys_problem'] != '', timeout=5)

    snapshot = service.snapshot()
    assert snapshot['hotkeys_problem'] == ('The pause and stop keys are not working here (no keyboard access). '
                                           'Use the Pause and Stop buttons on the page.')
    assert any(entry['level'] == 'warning' and 'not working here' in entry['message'] for entry in snapshot['log'])

    service.stop()                        # the button still stops it
    assert wait_for(lambda: not service.running)
    assert service.snapshot()['hotkeys_problem'] == ''   # nothing to warn about once nothing runs


@pytest.mark.parametrize('moment', ['waiting for the game', 'waiting for the mouse', 'paused', 'in the air',
                                    'putting on a lure', 'watching for a bite', 'before the move', 'before the click',
                                    'between casts'])
def test_nothing_is_sent_after_a_stop_whatever_the_loop_was_doing(moment):
    settings = replace(WITH_LURE if moment == 'putting on a lure' else HANDS_OFF if moment == 'waiting for the mouse' else BASE)
    game = Game(settings, on_frame=(lambda frame: SPLASH) if 'before the' in moment or moment == 'between casts' else None)
    sent_after_stop = []

    def stop_now():
        game.bot.stop('Stopped with F9.', by_user=True)
        game.controls.on_event = sent_after_stop.append   # from here on, any input at all is a failure
        game.clock.on_sleep = lambda count: None

    def on_sleep(count):
        bot, now = game.bot, game.clock.now
        if moment == 'waiting for the game' and bot.state == engine.WAITING and count > 20:
            stop_now()
        elif moment == 'waiting for the mouse' and bot.waiting_for == 'mouse' and bot.state == engine.WAITING:
            game.controls.pointer = (900 + 20 * count, 700)   # the mouse keeps moving, so it keeps waiting
            if count > 30:
                stop_now()
        elif moment == 'paused' and bot.state == engine.PAUSED and count > 20:
            stop_now()
        elif moment == 'in the air' and game.controls.presses('f') and now < 0.9:
            stop_now()
        elif moment == 'putting on a lure' and game.controls.presses('l') and not game.controls.presses('f'):
            stop_now()
        elif moment == 'watching for a bite' and bot.stats.casts == 1 and now > 2.0:
            stop_now()
        elif moment == 'before the move' and game.vision.frames >= 1 and game.controls.count('move') == 0:
            stop_now()
        elif moment == 'before the click' and game.controls.count('move') == 1 and game.controls.count('click') == 0:
            stop_now()
        elif moment == 'between casts' and game.controls.count('click') == 1:
            stop_now()

    if moment == 'waiting for the game':
        game.window.foreground = False
    if moment == 'paused':
        game.bot.set_paused(True)
    game.clock.on_sleep = on_sleep

    game.bot.run()

    assert game.bot.stop_reason == 'Stopped with F9.', f'the stop never came while {moment}'
    assert sent_after_stop == []


def test_a_stop_waits_for_an_input_that_is_already_on_its_way_and_nothing_follows_it():
    # The fishing thread is inside a key press when the stop arrives from another thread.
    game = Game()
    pressing, release, order = threading.Event(), threading.Event(), []

    def slow_press(event):
        if event[0] == 'press':
            pressing.set()
            release.wait(5)
            order.append('press finished')

    game.controls.on_event = slow_press
    runner = threading.Thread(target=game.bot.run)
    runner.start()
    assert pressing.wait(5)

    stopper = threading.Thread(target=lambda: (game.bot.stop('Stopped with F9.', by_user=True), order.append('stop returned')))
    stopper.start()
    time.sleep(0.2)
    assert order == []                    # the stop has been asked for, and is waiting for the press to finish
    release.set()
    stopper.join(5)
    runner.join(5)

    assert order == ['press finished', 'stop returned']
    assert [event[0] for event in game.controls.events] == ['press']   # and nothing after it


# ===== 2. No picture unless the game is known to be in front =====

def test_no_picture_is_taken_when_the_game_does_not_come_to_the_front(service, platform, monkeypatch):
    import fishbot.service as service_module
    monkeypatch.setattr(service_module, 'FOCUS_WAIT_SEC', 0.3)
    platform.window.foreground = False

    result = service.check_setup()

    assert result == {'ok': False, 'in_front': False,
                      'message': 'The game did not come to the front, so no picture was taken. Click on the game, then try again.'}
    assert platform.grabs == 0                                   # the screen was never read
    assert service.preview_jpeg() is None and service.snapshot()['preview'] == ''
    names = zipfile.ZipFile(io.BytesIO(service.report_zip(include_pictures=True))).namelist()
    assert not any(name.endswith('.jpg') for name in names)      # so there is nothing to export, even when asked


def test_the_front_is_checked_again_right_before_the_picture(service, platform):
    # In front when asked the first time, gone by the time the picture would be taken.
    answers = iter([True, True])

    def lose_it():
        platform.window.foreground = next(answers, False)

    platform.window.on_is_foreground = lose_it

    result = service.check_setup()

    assert result['ok'] is False and result['in_front'] is False
    assert platform.grabs == 0 and service.preview_jpeg() is None


def test_a_picture_is_thrown_away_when_the_front_changes_while_it_is_being_taken(service, platform):
    real_grabber = service._grabber

    class LosesTheFrontDuringTheGrab:
        def grab(self, region):
            frame = real_grabber.grab(region)
            platform.window.foreground = False     # something else came forward in that very moment
            return frame

    service._grabber = LosesTheFrontDuringTheGrab()

    result = service.check_setup()

    assert result['ok'] is False and result['in_front'] is False
    assert 'thrown away' in result['message']
    assert platform.grabs == 1
    assert service.preview_jpeg() is None and service.snapshot()['preview'] == ''
    assert not any(name.endswith('.jpg') for name in
                   zipfile.ZipFile(io.BytesIO(service.report_zip(include_pictures=True))).namelist())


def test_a_picture_is_thrown_away_when_the_game_window_moved_while_it_was_being_taken(service, platform):
    real_grabber = service._grabber

    class WindowMovesDuringTheGrab:
        def grab(self, region):
            frame = real_grabber.grab(region)
            platform.window.region_now = {'left': 40, 'top': 0, 'width': 640, 'height': 360}
            return frame

    service._grabber = WindowMovesDuringTheGrab()

    assert service.check_setup()['ok'] is False
    assert service.preview_jpeg() is None


def test_a_failed_check_does_not_leave_an_earlier_picture_on_show(service, platform, monkeypatch):
    import fishbot.service as service_module
    monkeypatch.setattr(service_module, 'FOCUS_WAIT_SEC', 0.3)
    assert service.check_setup()['ok'] is True
    assert service.preview_jpeg() is not None

    platform.window.foreground = False
    assert service.check_setup()['ok'] is False

    assert service.preview_jpeg() is None


def test_the_stop_key_ends_a_check_before_a_picture_is_taken(service, platform, monkeypatch):
    import fishbot.service as service_module
    monkeypatch.setattr(service_module, 'FOCUS_WAIT_SEC', 5.0)
    platform.window.foreground = False
    results = []
    checker = threading.Thread(target=lambda: results.append(service.check_setup()))
    checker.start()
    assert wait_for(lambda: service.snapshot()['checking'], timeout=3)

    platform.keys_down = {'f9'}
    checker.join(4)

    assert results and results[0]['stopped'] is True
    assert platform.grabs == 0
    assert platform.brought_back == []    # after a stop it does nothing more, not even switch windows


def test_a_session_cannot_start_while_a_check_is_running(service, platform, monkeypatch):
    import fishbot.service as service_module
    monkeypatch.setattr(service_module, 'FOCUS_WAIT_SEC', 2.0)
    platform.window.foreground = False
    checker = threading.Thread(target=service.check_setup)
    checker.start()
    assert wait_for(lambda: service.snapshot()['checking'], timeout=3)

    assert service.start() == ['It is checking your game. Try again in a moment.']
    service.stop()
    checker.join(5)


class LosesTheFrontWhileLooking(FakeVision):
    """The game loses the front during one particular look, after the loop checked that it had it."""

    def __init__(self, game, at_frame, sees):
        super().__init__(game.clock, sees)
        self.game, self.at_frame, self.last, self.forgotten = game, at_frame, None, 0

    def find_splash(self, region):
        position = super().find_splash(region)
        self.last = SimpleNamespace(detection=SimpleNamespace(score=0.5), note='')
        if self.frames == self.at_frame:
            self.game.window.foreground = False
        return position

    def forget_last(self):
        self.last = None
        self.forgotten += 1


def test_while_fishing_a_picture_taken_as_the_game_lost_the_front_is_dropped_unseen():
    game = Game()
    looks_passed_on = []
    game.bot._on_look = lambda cast, seconds, sighting: looks_passed_on.append(sighting)
    # The third look is the one that would have been a bite, and the one taken as the front was lost.
    game.bot._vision = game.vision = LosesTheFrontWhileLooking(game, at_frame=3, sees=lambda frame: SPLASH if frame == 3 else None)
    game.clock.on_sleep = lambda count: (not game.window.foreground) and game.bot.stop()

    game.bot.run()

    assert game.vision.forgotten == 1 and game.vision.last is None
    assert game.controls.count('move') == 0 and game.controls.count('click') == 0   # it looked like a bite, and was still not acted on
    assert len(looks_passed_on) == 2                          # nor kept for the report: only the two looks before it were
    assert 'The game was no longer the window in front, so that cast was dropped.' in game.messages


def test_in_practice_a_picture_taken_as_the_game_lost_the_front_is_dropped_unseen():
    game = Game(practice=True)
    game.bot._vision = game.vision = LosesTheFrontWhileLooking(game, at_frame=2, sees=lambda frame: SPLASH)
    game.clock.on_sleep = lambda count: (not game.window.foreground) and game.bot.stop()

    game.bot.run()

    # The first look was a sighting; the second, taken as the front was lost, counted for nothing.
    assert game.vision.forgotten == 1 and game.bot.stats.practice_detections == 1


# ===== 3. A test cast is one attempt, whatever happens =====

def single(settings=BASE, **options):
    game = Game(settings, **options)
    game.bot = FishingBot(settings, game.window, game.vision, game.controls, clock=game.clock, idle=game.clock.sleep,
                          log=game.messages.append, single_attempt=True,
                          on_click=lambda x, y, practised: game.recorded.append((x, y, practised)))
    return game


def test_a_test_cast_that_loses_the_front_does_not_cast_again(service, platform):
    platform.game.bite_after = (6.0, 6.5)
    assert service.start(test=True) == []
    assert wait_for(lambda: len(presses(platform)) == 1, timeout=15)
    time.sleep(1.5)

    # The game loses the front, and has it back as soon as the app has noticed. How soon that is, is not
    # for this test to say: the app asks at each look, and on a slow machine one look once outlasted the
    # 0.6 seconds this test used to allow, so the loss was never seen and the cast went on to its bite.
    platform.window.foreground = False
    assert wait_for(lambda: service.snapshot()['stats']['interrupted'] == 1, timeout=30)
    platform.window.foreground = True

    assert wait_for(lambda: not service.running, timeout=30)
    service.wait(5)
    time.sleep(1.0)
    snapshot = service.snapshot()
    assert len(presses(platform)) == 1                      # the old code pressed it a second time here
    assert snapshot['test_result'] == 'interrupted'
    assert snapshot['message'] == ('The test cast was interrupted: the game was no longer the window in front. '
                                   'It did not cast again.')
    assert (snapshot['stats']['casts'], snapshot['stats']['clicks'], snapshot['stats']['interrupted']) == (1, 0, 1)
    assert snapshot['stopped_by_safeguard'] is False


@pytest.mark.parametrize('outcome', ['clicked', 'no_bite', 'lost the front', 'mouse taken', 'paused', 'stopped',
                                     'window moved before the click', 'never in front'])
def test_one_attempt_means_one_press_of_the_fishing_key_at_most(outcome):
    settings = replace(HANDS_OFF if outcome == 'mouse taken' else BASE, cast_seconds=8)
    sees = None if outcome in ('no_bite', 'lost the front', 'mouse taken', 'paused', 'stopped') else SPLASH
    game = single(settings, on_frame=lambda frame: (
        setattr(game.window, 'foreground', False) if outcome == 'lost the front' and frame == 3 else None,
        setattr(game.controls, 'pointer', (5, 5)) if outcome == 'mouse taken' and frame == 3 else None,
        game.bot.set_paused(True) if outcome == 'paused' and frame == 3 else None,
        game.bot.stop('Stopped.', by_user=True) if outcome == 'stopped' and frame == 3 else None, sees)[-1])
    if outcome == 'window moved before the click':
        game.controls.on_event = lambda event: event[0] == 'move' and setattr(game.window, 'region', dict(REGION, left=300))
    if outcome == 'never in front':
        game.window.foreground = False
    # Whatever went wrong is put right again a moment later: the old code then cast a second time.
    game.clock.on_sleep = lambda count: outcome != 'never in front' and setattr(game.window, 'foreground', True)

    game.bot.run()

    expected = {'clicked': ('clicked', 'The test cast is done.'),
                'no_bite': ('no_bite', 'The test cast saw no bite.'),
                'lost the front': ('interrupted', 'The test cast was interrupted: the game was no longer the window in front. It did not cast again.'),
                'mouse taken': ('interrupted', 'The test cast was interrupted: the mouse was moved. It did not cast again.'),
                'paused': ('interrupted', 'The test cast was interrupted: it was paused. It did not cast again.'),
                'stopped': ('stopped', 'Stopped.'),
                'window moved before the click': ('interrupted', 'The test cast was interrupted: the game window moved. It did not cast again.'),
                'never in front': ('interrupted', 'The test cast was interrupted: the game never became the window in front. Nothing was pressed.')}
    assert (game.bot.attempt_outcome, game.bot.stop_reason) == expected[outcome]
    assert len(game.controls.presses('f')) == (0 if outcome == 'never in front' else 1)
    assert game.controls.count('click') == (1 if outcome == 'clicked' else 0)
    assert not game.bot.paused and not game.bot.stopped_by_safeguard


def test_a_test_cast_does_not_wait_for_the_game_for_ever():
    game = single()
    game.window.foreground = False

    game.bot.run()

    assert engine.SINGLE_ATTEMPT_WAIT_SEC <= game.clock.now <= engine.SINGLE_ATTEMPT_WAIT_SEC + 1
    assert game.controls.events == []


def test_the_page_is_told_that_a_stopped_test_was_stopped(service, platform):
    platform.game.bite_after = (1000, 1000)
    service.start(test=True)
    assert wait_for(lambda: len(presses(platform)) == 1, timeout=15)

    service.stop()

    assert wait_for(lambda: not service.running)
    snapshot = service.snapshot()
    assert (snapshot['test_result'], snapshot['message']) == ('stopped', 'Stopped.')
    assert platform.brought_back == []    # the person stopped it, so the windows are left as they are


# ===== 4. The time limit holds in every state =====

def limited(minutes=1, settings=BASE, started_at=None, **options):
    settings = replace(settings, stop_after_minutes=minutes)
    game = Game(settings, **options)
    game.bot = FishingBot(settings, game.window, game.vision, game.controls, clock=game.clock, idle=game.clock.sleep,
                          log=game.messages.append, practice=options.get('practice', False), started_at=started_at)
    game.sent = []
    game.controls.on_event = lambda event: game.sent.append((event[0], round(game.clock.now, 3)))
    return game


def late(game, limit=60.0):
    return [entry for entry in game.sent if entry[1] >= limit]


def test_a_bite_that_comes_after_the_limit_is_not_clicked():
    # The cast in flight when the minute is up bites two seconds later. The old code clicked it at 63 s.
    game = limited()
    game.vision.on_frame = lambda frame: game.spot(1) if game.clock.now >= 62.0 else None

    game.bot.run()

    assert late(game) == [] and game.controls.count('click') == 0
    assert 60.0 <= game.clock.now < 60.5
    assert game.bot.stop_reason == 'Stopped: your 1 minute limit is up.' and not game.bot.stopped_by_safeguard


@pytest.mark.parametrize('state', ['waiting for the game', 'waiting for the mouse', 'paused'])
def test_the_limit_ends_a_session_that_is_only_waiting(state):
    game = limited(settings=HANDS_OFF if state == 'waiting for the mouse' else BASE)
    if state == 'waiting for the game':
        game.window.foreground = False
    elif state == 'paused':
        game.bot.set_paused(True)
    else:
        game.clock.on_sleep = lambda count: setattr(game.controls, 'pointer', (20 * count % 1800, 100))   # never left alone

    game.bot.run()

    assert game.bot.stop_reason == 'Stopped: your 1 minute limit is up.'
    assert 60.0 <= game.clock.now < 60.5      # the old code was still waiting at 90 seconds, and for ever
    assert game.sent == []


def test_the_limit_falls_between_the_bite_and_the_click():
    # Seen at 59.6 s. Moving the pointer and clicking would both land after 60 s, so neither happens.
    game = limited()
    game.vision.on_frame = lambda frame: game.spot(1) if game.clock.now >= 59.6 else None

    game.bot.run()

    assert late(game) == []
    assert game.bot.stop_reason == 'Stopped: your 1 minute limit is up.'


def test_the_limit_falls_between_the_move_and_the_click(monkeypatch):
    monkeypatch.setattr(engine.random, 'random', lambda: 0.9)       # the two short waits around the move
    game = limited()
    game.vision.on_frame = lambda frame: game.spot(1) if game.clock.now >= 58.6 else None

    game.bot.run()

    moves = [entry for entry in game.sent if entry[0] == 'move']
    assert moves and moves[-1][1] < 60.0      # the pointer was moved in time...
    assert late(game) == []                   # ...and the click that would have come after the limit was not made
    assert game.bot.stats.clicks == game.controls.count('click')


def test_the_limit_ends_the_wait_after_putting_on_a_lure_and_the_wait_between_casts(monkeypatch):
    monkeypatch.setattr(engine.random, 'randrange', lambda low, high: 2)
    game = limited(settings=WITH_LURE)
    game.vision.on_frame = lambda frame: None

    game.bot.run()

    assert late(game) == [] and 60.0 <= game.clock.now < 60.5


def test_the_limit_counts_from_when_the_session_was_asked_for_so_a_slow_start_uses_it_up():
    # Asked for at 0; loading took 61 seconds; the loop starts with its minute already gone.
    game = limited(started_at=0.0)
    game.clock.now = 61.0

    game.bot.run()

    assert game.sent == [] and game.window.focus_calls == 0 and game.vision.frames == 0
    assert game.bot.stop_reason == 'Stopped: your 1 minute limit is up.'


def test_time_spent_paused_counts_towards_the_limit():
    game = limited(minutes=2)
    game.vision.on_frame = lambda frame: None

    def pause_for_a_while(count):
        if 10.0 <= game.clock.now < 10.2 and not game.bot.paused:
            game.bot.set_paused(True)
        elif game.clock.now >= 100.0 and game.bot.paused:
            game.bot.set_paused(False)

    game.clock.on_sleep = pause_for_a_while
    game.bot.run()

    assert 120.0 <= game.clock.now < 120.5    # not 120 seconds of fishing: 120 seconds on the clock
    assert late(game, 120.0) == []


def test_the_limit_ends_practice_too():
    game = limited(practice=True)
    game.vision.on_frame = lambda frame: None

    game.bot.run()

    assert 60.0 <= game.clock.now < 60.5 and game.sent == []


def test_the_service_counts_the_limit_from_the_request_not_from_when_loading_ended(service, platform, monkeypatch):
    import fishbot.service as service_module
    asked = {}
    real_bot = service_module.FishingBot

    def remember(*arguments, **options):
        asked.update(started_at=options.get('started_at'), stop_request=options.get('stop_request'), built=time.monotonic())
        return real_bot(*arguments, **options)

    monkeypatch.setattr(service_module, 'FishingBot', remember)
    service.store.update({'stop_after_minutes': 30})
    release = slow_to_load(platform)
    before = time.monotonic()
    service.start()
    returned = time.monotonic()
    time.sleep(0.5)
    left_while_loading = service.snapshot()['session']['seconds_left']
    release.set()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    assert before <= asked['started_at'] <= returned            # the moment Start was pressed, taken before it answered
    assert asked['built'] - asked['started_at'] >= 0.5          # and loading time came off the limit
    assert asked['stop_request'] is service._session.stop
    assert left_while_loading is not None and left_while_loading <= 30 * 60
    assert service.snapshot()['session']['limit_minutes'] == 30


# ===== 5. Sessions are kept apart =====

def run_a_test_cast(service):
    assert service.start(test=True) == []
    assert wait_for(lambda: not service.running, timeout=40)
    service.wait(5)
    return service.snapshot()


def test_two_sessions_have_different_names_and_the_report_holds_only_the_last(service, platform):
    first = run_a_test_cast(service)
    first_looks = service._recorder.casts()[0]['looks']
    first_text = service.report_preview()['text']
    second = run_a_test_cast(service)

    casts = service._recorder.casts()
    text = service.report_preview()['text']
    assert first['session']['id'] and first['session']['id'] != second['session']['id']
    assert [cast['cast'] for cast in casts] == [1]
    # The old code piled the second session on top of the first. Asked directly: is any look of the first
    # still there? (How many looks a session has says nothing: on a slow computer a cast can see no bite
    # and run its whole length.)
    assert first_looks and not any(look is old for look in casts[0]['looks'] for old in first_looks)
    assert f'Session: {second["session"]["id"]}' in text and first['session']['id'] not in text
    assert text.count('Test cast: it casts once') == 1 and first_text.count('Test cast: it casts once') == 1
    # The first session's click is gone: whatever is on show belongs to the second.
    assert all(click['session'] == first['session']['id'] for click in first['clicks'])
    assert all(click['session'] == second['session']['id'] for click in second['clicks'])


def test_a_new_session_does_not_show_the_last_sessions_picture(service, platform):
    release = None
    run_a_test_cast(service)
    assert service.preview_jpeg() is not None and service.snapshot()['preview'].startswith('still-')

    release = slow_to_load(platform)
    service._controls = None              # so the next start has to load again, and can be held there
    service.start()
    try:
        assert service.snapshot()['state'] == 'starting'
        assert service.preview_jpeg() is None and service.snapshot()['preview'] == ''
        assert service.snapshot()['clicks'] == []
    finally:
        release.set()


def test_the_diagnostic_history_can_be_erased(service, platform):
    run_a_test_cast(service)
    before = service.report_preview()
    assert before['pictures']['casts'] > 0 and before['pictures']['clicks'] == 1 and before['pictures']['last']

    assert service.erase_history() == {'erased': True}

    after = service.report_preview()
    assert after['pictures'] == {'casts': 0, 'clicks': 0, 'last': False, 'bytes': 0}
    assert service.snapshot()['clicks'] == [] and service.preview_jpeg() is None
    assert [entry['message'] for entry in service.snapshot()['log']] == ['The diagnostic history was erased.']
    assert 'Test cast' not in after['text']
    assert not any(name.endswith('.jpg') for name in
                   zipfile.ZipFile(io.BytesIO(service.report_zip(include_pictures=True))).namelist())


def test_erasing_while_it_runs_keeps_the_session_going(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['stats']['clicks'] >= 1)

    service.erase_history()

    assert service.running
    assert wait_for(lambda: service.snapshot()['stats']['clicks'] >= 2, timeout=30)
    # A click is counted first and its picture is kept a moment later, so wait for the picture.
    assert wait_for(lambda: len(service.snapshot()['clicks']) >= 1, timeout=10)


# ===== Found on the way: the model is only loaded when it is needed =====

def test_a_movement_only_session_never_loads_the_vision_model(service, platform, monkeypatch):
    loaded = []
    real = service._detector_for
    monkeypatch.setattr(service, '_detector_for', lambda threads: loaded.append(threads) or real(threads))
    platform.game.bite_after = (4.0, 4.5)
    service.store.update({'spot_bites_by': 'movement'})

    assert service.check_setup()['ok'] is True       # the check needs no model either
    snapshot = run_a_test_cast(service)

    assert loaded == [] and service._detector is None
    assert snapshot['test_result'] == 'clicked' and snapshot['session']['method'] == 'movement'


def test_the_vision_model_is_loaded_once_and_kept_for_the_next_session_that_needs_it(service, platform, monkeypatch):
    # Letting go of it after every session and loading it again made every later Start slower and, measured
    # over many sessions, left the app holding more memory than keeping it (tools/benchmark.py --cycles 30).
    from fishbot import detector as detector_module
    loads = []
    real = detector_module.SplashDetector
    monkeypatch.setattr(detector_module, 'SplashDetector', lambda *given: loads.append(given) or real(*given))

    for _ in range(3):
        service.start()
        assert wait_for(lambda: service.snapshot()['stats']['inference_ms'] > 0)   # it has looked at least once
        service.stop()
        service.wait(10)
    assert service.check_setup()['ok'] is True

    assert len(loads) == 1 and service._detector is not None
    assert service.snapshot()['stats']['inference_ms'] > 0


def test_the_vision_model_is_let_go_of_when_a_session_goes_by_movement_alone(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['stats']['inference_ms'] > 0)
    service.stop()
    service.wait(10)
    assert service._detector is not None

    service.store.update({'spot_bites_by': 'movement'})
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    assert service._detector is None                         # not kept for a session that does not use it
    service.stop()
    service.wait(10)
    assert service._detector is None
    assert service.snapshot()['stats']['inference_ms'] > 0   # the last number it measured stays readable


def test_a_check_by_movement_alone_lets_go_of_the_vision_model_too(service, platform):
    assert service.check_setup()['ok'] is True
    assert service._detector is not None

    service.store.update({'spot_bites_by': 'movement'})
    assert service.check_setup()['ok'] is True

    assert service._detector is None


def test_the_vision_model_is_let_go_of_when_the_app_closes(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['stats']['inference_ms'] > 0)

    service.shutdown()

    assert service._detector is None and not service.running


def test_a_missing_model_file_is_said_plainly_and_movement_still_works(platform, tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', platform.SYSTEM)
    store.update({'fishing_key': 'f'})
    service = BotService(platform, store, model_path=tmp_path / 'not-there.onnx')
    try:
        problems = service.start()
        assert problems == ['The vision model file is missing (not-there.onnx). Get the project folder again, or choose '
                            '"By movement" under Detection, which does not need it.']
        assert not service.running and platform.game.events == []
        assert service.check_setup()['ok'] is True           # the check shows the picture without the model

        store.update({'spot_bites_by': 'movement'})
        assert service.start() == []
        assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    finally:
        service.shutdown()
