"""The background service, driven through the simulated game with the real detector."""
import collections
import threading
import time

import pytest

from fishbot import platforms
from fishbot.platforms import GameWindowNotFound, demo
from fishbot.service import BotService
from fishbot.settings import SettingsStore


class DemoPlatform:
    """The demo platform with its own game, so tests do not share state, and scriptable hotkeys."""

    SYSTEM, LABEL, SETUP_NOTES = demo.SYSTEM, demo.LABEL, demo.SETUP_NOTES

    def __init__(self, bite_after=(2.1, 2.3)):  # a bite sooner than 2 s after casting counts as suspicious
        self.game = demo.DemoGame(bite_after=bite_after)
        self.keys_down = set()
        self.key_asks = collections.Counter()   # how often the app asked about each key
        self.window_missing = False
        self.missing_permissions = []
        self.brought_back = []

    def facts(self):
        return demo.facts()

    def front_window(self):
        return 'the page'

    def bring_to_front(self, window):
        self.brought_back.append(window)

    def find_game_window(self):
        if self.window_missing:
            raise GameWindowNotFound('World of Warcraft does not seem to be open. Start the game, then try again.')
        return demo.DemoWindow()

    def key_is_down(self, name):
        self.key_asks[name] += 1
        return name in self.keys_down

    def permission_problems(self):
        return list(self.missing_permissions)

    def create_controls(self):
        return demo.DemoControls(self.game)

    def create_grabber(self):
        return demo.DemoGrabber(self.game)


@pytest.fixture
def platform():
    return DemoPlatform()


@pytest.fixture
def service(platform, tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', platform.SYSTEM)
    store.update({'fishing_key': 'f', 'checks_per_second': 15})
    service = BotService(platform, store)
    yield service
    service.shutdown()


def wait_for(condition, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_will_not_start_without_a_fishing_key(platform, tmp_path):
    service = BotService(platform, SettingsStore(tmp_path / 'settings.json', platform.SYSTEM))

    assert service.start() == ['Pick your fishing key first.']
    assert not service.running


def test_will_not_start_when_the_game_is_not_running(service, platform):
    platform.window_missing = True

    assert service.start() == ['World of Warcraft does not seem to be open. Start the game, then try again.']
    assert service.snapshot()['state'] == 'idle'


def test_will_not_start_until_the_system_allows_it(service, platform):
    platform.missing_permissions = ['macOS is not letting the bot press keys or click.']

    assert service.start() == ['macOS is not letting the bot press keys or click.']
    assert service.check_setup() == {'ok': False, 'message': 'macOS is not letting the bot press keys or click.'}
    assert not service.running
    assert platform.game.events == []


def test_status_is_still_answered_while_the_model_and_controls_load(service, platform):
    release = threading.Event()
    real_controls = platform.create_controls

    def slow_controls():
        release.wait(10)
        return real_controls()

    platform.create_controls = slow_controls
    service.start()
    try:
        assert wait_for(lambda: service._load_lock.locked(), timeout=5)
        started = time.monotonic()
        snapshot = service.snapshot()
        assert time.monotonic() - started < 0.5
        assert snapshot['state'] == 'starting' and snapshot['running'] is True
    finally:
        release.set()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')


def test_fishes_end_to_end_with_the_real_detector(service, platform):
    assert service.start() == []
    assert service.start() == ['It is already running.']

    assert wait_for(lambda: service.snapshot()['stats']['clicks'] >= 1)
    running = service.snapshot()
    service.stop()
    service.wait(10)
    stopped = service.snapshot()

    kinds = [event[0] for event in platform.game.events]
    assert kinds[:3] == ['press', 'move', 'click']
    assert platform.game.events[0] == ('press', 'f')
    # The click lands where the simulated game put the splash for that cast.
    assert platform.game.events[1][1:] == pytest.approx(platform.game.landings[0], abs=6)
    assert platform.game.events[2] == ('click', 'right', platform.game.events[1][1], platform.game.events[1][2])
    assert running['running'] and running['state'] == 'fishing'
    assert running['stats']['inference_ms'] > 0
    assert not stopped['running'] and stopped['state'] == 'idle'
    assert stopped['message'] == 'Stopped.'
    assert stopped['stats']['clicks'] >= 1  # the last session's numbers stay visible


def test_every_click_is_kept_with_the_picture_it_was_based_on(service, platform):
    assert service.snapshot()['clicks'] == []

    service.start()
    assert wait_for(lambda: service.snapshot()['stats']['clicks'] >= 1)
    service.stop()
    service.wait(10)

    newest = service.snapshot()['clicks'][0]
    assert (newest['x'], newest['y']) == pytest.approx(platform.game.landings[newest['id'] - 1], abs=6)
    assert newest['practice'] is False and newest['score'] >= 0.8
    assert 'picture' not in newest
    assert service.click_jpeg(newest['id'])[:2] == b'\xff\xd8'
    assert service.click_jpeg(999) is None


def test_a_test_cast_is_one_cast_and_hands_the_page_back(service, platform):
    service.store.update({'lure_enabled': True, 'lure_key': '2'})

    assert service.start(test=True) == []
    assert wait_for(lambda: not service.running, timeout=30)
    service.wait(10)

    snapshot = service.snapshot()
    assert (snapshot['test'], snapshot['test_result']) == (True, 'clicked')
    assert (snapshot['stats']['casts'], snapshot['stats']['clicks']) == (1, 1)
    assert snapshot['message'] == 'The test cast is done.'
    assert snapshot['stopped_by_safeguard'] is False
    assert [event[1] for event in platform.game.events if event[0] == 'press'] == ['f']  # one cast, and no lure
    assert platform.brought_back == ['the page']
    assert service.store.settings.stop_after_clicks == 0  # the saved settings are untouched


def test_by_movement_alone_it_fishes_without_the_model_having_a_say(service, platform):
    # The bobber has to be found and watched floating for a moment before a bite can be told from it,
    # so the fish bites a few seconds after the cast, as it does in the game.
    platform.game.bite_after = (4.0, 4.5)
    service.store.update({'spot_bites_by': 'movement'})

    service.start()
    assert wait_for(lambda: service.snapshot()['stats']['clicks'] >= 2, timeout=60)
    service.stop()
    service.wait(10)

    snapshot = service.snapshot()
    clicks = [event for event in platform.game.events if event[0] == 'click']
    assert len(clicks) >= 2
    for click in clicks:
        # On a bobber, wherever it landed. Matched by place, not by count: a slow machine may miss a cast.
        nearest = min(platform.game.landings, key=lambda landing: abs(landing[0] - click[2]) + abs(landing[1] - click[3]))
        assert click[2:] == pytest.approx(nearest, abs=12)
    # Each click says how it was spotted, with movement's own measure. The model was never asked,
    # so there is no score to show, and certainly not "0% sure".
    assert snapshot['clicks'] and all(click['by'] == 'movement' and click['score'] is None for click in snapshot['clicks'])
    assert all(click['strength'] >= 1.0 for click in snapshot['clicks'])   # 1.0 is what counts as a bite
    assert snapshot['stats']['by_movement'] == snapshot['stats']['clicks'] and snapshot['stats']['by_look'] == 0


def test_practice_goes_by_look_whatever_is_chosen(service, monkeypatch):
    # Practice has no cast of its own, so there is nothing to find a bobber after.
    import fishbot.service as service_module

    chosen = []
    real_vision = service_module.Vision

    def remember(*arguments, **options):
        chosen.append(options.get('spot_bites_by'))
        return real_vision(*arguments, **options)

    monkeypatch.setattr(service_module, 'Vision', remember)
    service.store.update({'spot_bites_by': 'movement'})

    service.start(practice=True)
    assert wait_for(lambda: service.snapshot()['state'] == 'practice')
    service.stop()
    service.wait(10)

    assert chosen == ['look']


def test_a_test_cast_ends_rather_than_pauses_when_the_mouse_is_taken(service, monkeypatch):
    # A paused test cast would never finish, and the page would wait for it for ever.
    import fishbot.service as service_module

    asked = []
    real_bot = service_module.FishingBot

    def remember(*arguments, **options):
        asked.append(options.get('stop_if_mouse_moves'))
        return real_bot(*arguments, **options)

    monkeypatch.setattr(service_module, 'FishingBot', remember)

    service.start(test=True)
    assert wait_for(lambda: not service.running, timeout=30)
    service.wait(10)
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    service.stop()
    service.wait(10)

    assert asked == [True, False]


def test_a_test_cast_with_no_bite_says_so_without_an_alarm(service, platform):
    platform.game.bite_after = (1000, 1000)
    service.store.update({'cast_seconds': 5})

    service.start(test=True)
    assert wait_for(lambda: not service.running, timeout=30)
    service.wait(10)

    snapshot = service.snapshot()
    assert snapshot['test_result'] == 'no_bite'
    assert snapshot['message'] == ('The test cast saw no bite. It watched your bobber until it was pulled in, '
                                   'and it never moved like a bite.')
    assert snapshot['stopped_by_safeguard'] is False
    assert platform.brought_back == ['the page']


def test_a_normal_session_does_not_take_the_front_from_you(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    service.stop()
    service.wait(10)

    assert platform.brought_back == []
    assert (service.snapshot()['test'], service.snapshot()['test_result']) == (False, '')


def test_the_report_holds_the_last_casts_the_clicks_and_the_log(service, platform):
    import io
    import zipfile

    service.start(test=True)
    assert wait_for(lambda: not service.running, timeout=30)
    service.wait(10)

    archive = zipfile.ZipFile(io.BytesIO(service.report_zip(include_pictures=True)))
    names = archive.namelist()
    text = archive.read('report.txt').decode()

    assert 'Pretend game: no real screen or game window is used.' in text
    assert 'fishing_key: f' in text and 'and clicked the bobber (click 1).' in text
    assert 'Cast 1:' in text and 'A bite was called at' in text
    assert f'Session: {service.snapshot()["session"]["id"]}' in text
    assert 'whether a click caught a fish: not known' in text
    assert any(name.startswith('casts/cast-0001/') and name.endswith('.jpg') for name in names)
    assert any(name.startswith('clicked/click-001-look-score-') for name in names) and 'last-picture.jpg' in names

    # Without that choice, the very same report holds words and numbers only.
    plain = zipfile.ZipFile(io.BytesIO(service.report_zip())).namelist()
    assert 'report.txt' in plain and 'casts/cast-0001/looks.json' in plain
    assert not any(name.endswith('.jpg') for name in plain)


def test_a_report_can_be_made_before_anything_has_happened(service):
    import io
    import zipfile

    text = zipfile.ZipFile(io.BytesIO(service.report_zip())).read('report.txt').decode()

    assert 'No cast has been recorded.' in text and 'state: idle' in text


def test_checking_the_game_hands_the_page_back(service, platform):
    result = service.check_setup()

    assert result['ok'] is True
    assert platform.brought_back == ['the page']


def test_practice_needs_no_keys_because_it_presses_none(platform, tmp_path):
    service = BotService(platform, SettingsStore(tmp_path / 'fresh.json', platform.SYSTEM))
    try:
        assert service.start() == ['Pick your fishing key first.']
        assert service.start(practice=True) == []
        assert wait_for(lambda: service.snapshot()['state'] == 'practice')
    finally:
        service.shutdown()
    assert platform.game.events == []


def test_the_pretend_game_does_not_promise_keys_that_do_nothing(service):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    service.stop()
    service.wait(10)

    lines = [entry['message'] for entry in service.snapshot()['log']]
    assert lines[0] == 'Started. This is the pretend game, so use the buttons on this page to pause and stop.'
    assert not any('F8' in line for line in lines)


def test_the_page_is_told_what_it_is_waiting_for(service):
    assert service.snapshot()['waiting_for'] == ''

    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    assert service.snapshot()['waiting_for'] in ('game', 'mouse')  # the engine's own value is passed on


def test_practice_sends_nothing_and_still_records_what_it_would_click(service, platform):
    assert service.start(practice=True) == []
    assert wait_for(lambda: service.snapshot()['state'] == 'practice')

    platform.game.cast()  # the user casts in the game themselves
    assert wait_for(lambda: service.snapshot()['stats']['practice_detections'] >= 1)
    service.stop()
    service.wait(10)

    snapshot = service.snapshot()
    assert platform.game.events == []
    assert snapshot['clicks'][0]['practice'] is True
    assert (snapshot['clicks'][0]['x'], snapshot['clicks'][0]['y']) == pytest.approx(platform.game.landings[0], abs=6)
    assert snapshot['stats']['clicks'] == 0 and snapshot['stats']['casts'] == 0
    assert snapshot['practice'] is True

    service.start()  # a normal start afterwards is a normal session again
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    assert service.snapshot()['practice'] is False


def test_a_stop_by_a_safeguard_is_marked_as_one(service, platform):
    # Nothing ever bites, and the bot gives up after one miss.
    platform.game.bite_after = (1000, 1000)
    service.store.update({'stop_after_misses': 1, 'cast_seconds': 5})
    service.start()

    assert wait_for(lambda: not service.running, timeout=30)

    snapshot = service.snapshot()
    assert snapshot['stopped_by_safeguard'] is True
    assert snapshot['message'].startswith('Stopped: no bite seen on the last cast.')

    service.store.update({'stop_after_misses': 0})
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    assert service.snapshot()['stopped_by_safeguard'] is False  # a new session starts clean


def test_a_stop_by_the_user_is_not_marked_as_a_safeguard(service):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')
    service.stop()
    service.wait(10)

    assert service.snapshot()['stopped_by_safeguard'] is False


def test_pause_and_resume(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    service.set_paused(True)
    assert wait_for(lambda: service.snapshot()['state'] == 'paused')
    events_while_paused = len(platform.game.events)
    time.sleep(0.6)
    assert len(platform.game.events) == events_while_paused

    service.set_paused(False)
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')


def test_hotkeys_pause_and_stop_the_session(service, platform):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    platform.keys_down = {'f8'}
    assert wait_for(lambda: service.snapshot()['state'] == 'paused')
    time.sleep(0.5)  # holding the key down must not toggle again
    assert service.snapshot()['state'] == 'paused'

    platform.keys_down = set()
    asked = platform.key_asks['f8']
    assert wait_for(lambda: platform.key_asks['f8'] >= asked + 2)   # the app has seen the key come up, however busy the machine
    platform.keys_down = {'f8'}
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    platform.keys_down = {'f9'}
    assert wait_for(lambda: not service.running)
    assert service.snapshot()['message'] == 'Stopped with F9.'


def test_an_error_in_the_loop_is_reported_and_the_service_survives(service, platform):
    class BrokenControls:
        def press(self, key):
            raise RuntimeError('keyboard unplugged')

    platform.create_controls = BrokenControls
    assert service.start() == []
    assert wait_for(lambda: not service.running)

    snapshot = service.snapshot()
    assert snapshot['message'] == 'Stopped because something went wrong: keyboard unplugged'
    assert snapshot['log'][-1]['level'] == 'error'
    assert snapshot['state'] == 'idle'


def test_stop_pressed_while_the_model_is_still_loading_is_not_lost(service, platform):
    release = threading.Event()
    real_controls = platform.create_controls

    def slow_controls():
        release.wait(10)
        return real_controls()

    platform.create_controls = slow_controls
    assert service.start() == []
    assert service.snapshot()['state'] == 'starting'

    service.stop('Stopped.')
    release.set()

    assert wait_for(lambda: not service.running)
    assert platform.game.events == []
    assert service.snapshot()['message'] == 'Stopped.'


def test_pause_pressed_while_the_model_is_still_loading_is_not_lost(service, platform):
    release = threading.Event()
    real_controls = platform.create_controls

    def slow_controls():
        release.wait(10)
        return real_controls()

    platform.create_controls = slow_controls
    assert service.start() == []
    service.set_paused(True)
    release.set()

    assert wait_for(lambda: service.snapshot()['state'] == 'paused')
    time.sleep(1.5)
    assert platform.game.events == []


def test_snapshot_only_returns_log_lines_after_the_cursor(service):
    service.log('one')
    cursor = service.snapshot()['log_cursor']
    service.log('two')

    assert [entry['message'] for entry in service.snapshot(since=cursor)['log']] == ['two']


def test_snapshot_describes_the_platform_and_settings(service):
    snapshot = service.snapshot()

    assert snapshot['platform']['system'] == 'demo'
    assert snapshot['settings']['fishing_key'] == 'f'
    assert snapshot['problems'] == []
    assert 'f8' in snapshot['hotkeys'] and 'f' in snapshot['keys']
    assert snapshot['preview'] == ''


def test_check_setup_takes_a_picture_and_reports_on_it(service):
    assert service.preview_jpeg() is None

    result = service.check_setup()

    assert result['ok'] and result['in_front'] and not result['blank']
    assert (result['width'], result['height']) == (640, 360)
    assert result['best_score'] < 0.2
    assert service.preview_jpeg()[:2] == b'\xff\xd8'
    assert service.snapshot()['preview'].startswith('still-')


def test_check_setup_is_refused_while_fishing(service):
    service.start()
    assert wait_for(lambda: service.snapshot()['state'] == 'fishing')

    assert service.check_setup()['ok'] is False


def test_check_setup_explains_a_missing_game(service, platform):
    platform.window_missing = True

    result = service.check_setup()

    assert result == {'ok': False, 'message': 'World of Warcraft does not seem to be open. Start the game, then try again.'}


def test_preview_is_live_while_fishing_and_kept_afterwards(service):
    service.start()
    assert wait_for(lambda: service.snapshot()['preview'].startswith('live-'))
    assert service.preview_jpeg()[:2] == b'\xff\xd8'

    # Every look gets a new tag, otherwise the page would keep showing an old picture.
    tags = set()
    assert wait_for(lambda: tags.add(service.snapshot()['preview']) or len(tags) >= 5)
    assert all(tag.startswith('live-') for tag in tags)

    service.stop()
    service.wait(10)

    assert service.snapshot()['preview'].startswith('still-')
    assert service.preview_jpeg()[:2] == b'\xff\xd8'


def test_the_shipped_demo_platform_has_the_interface_the_service_needs():
    module = platforms.load(demo=True)

    for name in ('SYSTEM', 'LABEL', 'SETUP_NOTES', 'find_game_window', 'key_is_down',
                 'create_controls', 'create_grabber'):
        assert hasattr(module, name)
