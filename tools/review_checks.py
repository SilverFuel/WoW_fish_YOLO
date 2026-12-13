"""Try to reproduce the defects that the 2.1 review found in version 2.0.0.

    python tools/review_checks.py                  this copy of the project
    python tools/review_checks.py /path/to/copy    another copy, for example version 2.0.0

Every check prints REPRODUCED (the defect is there) or NOT REPRODUCED, with what was seen. It ends
with 0 when nothing was reproduced. Run against version 2.0.0 it reproduces all ten; that is how the
defects were confirmed before anything was changed.

Nothing here touches a real screen, keyboard or mouse: it uses the pretend game and stand-ins.
"""
import inspect
import io
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import replace
from pathlib import Path

PROJECT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'tests'))

from fishbot import engine  # noqa: E402
from fishbot.engine import FishingBot  # noqa: E402
from fishbot.platforms import demo  # noqa: E402
from fishbot.service import BotService  # noqa: E402
from fishbot.settings import Settings, SettingsStore  # noqa: E402

RESULTS = []


def report(name, reproduced, seen):
    RESULTS.append((name, reproduced, seen))
    print(f'{"REPRODUCED" if reproduced else "NOT REPRODUCED":15} {name}\n{"":15} {seen}\n', flush=True)


class Window(demo.DemoWindow):
    def __init__(self):
        self.foreground = True

    def is_foreground(self):
        return self.foreground


class Platform:
    SYSTEM, LABEL, SETUP_NOTES = 'test', 'Test', []

    def __init__(self, bite_after=(2.1, 2.3)):
        self.game = demo.DemoGame(bite_after=bite_after)
        self.window = Window()
        self.keys_down = set()
        self.brought_back = []

    def facts(self):
        return ['Pretend game.']

    def front_window(self):
        return 'the page'

    def bring_to_front(self, window):
        self.brought_back.append(window)

    def find_game_window(self):
        return self.window

    def key_is_down(self, name):
        return name in self.keys_down

    def permission_problems(self):
        return []

    def create_controls(self):
        return demo.DemoControls(self.game)

    def create_grabber(self):
        return demo.DemoGrabber(self.game)


def new_service(platform, **changes):
    folder = Path(tempfile.mkdtemp())
    store = SettingsStore(folder / 'settings.json', 'demo')
    store.update({'fishing_key': 'f', 'checks_per_second': 15, **changes})
    return BotService(platform, store)


def report_names(service):
    """The files in a report with everything in it. Since 2.1 pictures have to be asked for."""
    if 'include_pictures' in inspect.signature(service.report_zip).parameters:
        data = service.report_zip(include_pictures=True)
    else:
        data = service.report_zip()
    return zipfile.ZipFile(io.BytesIO(data)).namelist()


def wait_for(condition, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


# 1. The stop key during start-up
def stop_key_while_starting():
    platform = Platform()
    loading, release = threading.Event(), threading.Event()
    real = platform.create_controls

    def slow():
        loading.set()
        release.wait(10)
        return real()

    platform.create_controls = slow
    service = new_service(platform)
    service.start()
    loading.wait(10)
    platform.keys_down = {'f9'}   # pressed and held for half a second while it is still loading
    time.sleep(0.5)
    platform.keys_down = set()
    time.sleep(0.2)
    release.set()
    wait_for(lambda: any(event[0] == 'press' for event in platform.game.events) or not service.running, 10)
    time.sleep(0.5)
    presses = [event for event in platform.game.events if event[0] == 'press']
    still_running = service.running
    service.shutdown()
    report('1. Stop key pressed while it is starting up is ignored, and a cast follows',
           bool(presses) and still_running,
           f'key presses sent after F9: {presses}; still running: {still_running}')


# 2. A picture is taken and exported although the game never came to the front
def picture_without_the_game_in_front():
    import fishbot.service as service_module
    service_module.FOCUS_WAIT_SEC = 0.3
    platform = Platform()
    platform.window.foreground = False
    service = new_service(platform)
    result = service.check_setup()
    picture = service.preview_jpeg()
    names = report_names(service)
    service.shutdown()
    report('2. "Check my game" takes a picture although the game is not in front, and the report includes it',
           picture is not None or 'last-picture.jpg' in names,
           f'in_front={result.get("in_front")}; picture kept: {picture is not None} ({len(picture or b"")} bytes); '
           f'in the report: {[name for name in names if name.endswith(".jpg")]}')


# 3. A test cast that casts twice
def test_cast_casts_twice():
    platform = Platform(bite_after=(6.0, 6.5))
    service = new_service(platform)
    service.start(test=True)
    wait_for(lambda: any(event[0] == 'press' for event in platform.game.events), 15)
    time.sleep(1.5)
    platform.window.foreground = False       # the game loses the front for a moment during the one cast
    time.sleep(0.6)
    platform.window.foreground = True
    wait_for(lambda: not service.running, 40)
    service.wait(5)
    presses = [event for event in platform.game.events if event[0] == 'press']
    snapshot = service.snapshot()
    service.shutdown()
    report('3. A single test cast presses the fishing key twice after the game loses the front for a moment',
           len(presses) > 1,
           f'fishing key presses: {len(presses)}; casts counted: {snapshot["stats"]["casts"]}; '
           f'result: {snapshot["test_result"]!r}; message: {snapshot["message"]!r}')


# 4. The time limit
def time_limit():
    from test_engine import BASE, Game

    # (a) a click after the limit: the bite of the cast in flight arrives a second after the minute is up.
    # Casts of 45 seconds, so that the second one is in flight at 60 s whatever the short random waits
    # between casts come to. With shorter casts the minute can fall between two of them, and then even
    # 2.0.0 stops in time: this check would say "reproduced" on some runs and not on others.
    settings = replace(BASE, stop_after_minutes=1, cast_seconds=20)
    times = []
    game2 = Game(replace(settings, cast_seconds=45))
    game2.vision.on_frame = lambda frame: (game2.spot(1) if game2.clock.now >= 61.0 else None)
    game2.controls.on_event = lambda event: times.append((event[0], round(game2.clock.now, 2)))
    game2.bot.run()
    after = [entry for entry in times if entry[1] > 60.0]
    report('4a. With a 1 minute limit, input is still sent after 60 seconds',
           bool(after), f'input after the limit: {after}; stopped at {round(game2.clock.now, 2)} s with {game2.bot.stop_reason!r}')

    # (b) waiting for the game: the limit is never looked at
    game3 = Game(settings)
    game3.window.foreground = False
    seen = {}

    def watch(count):
        if game3.clock.now >= 90.0 and 'at90' not in seen:
            seen['at90'] = game3.bot.state
            game3.bot.stop('the check ended it')

    game3.clock.on_sleep = watch
    game3.bot.run()
    report('4b. With a 1 minute limit, the session is still alive at 90 seconds while it waits for the game',
           seen.get('at90') == engine.WAITING and game3.bot.stop_reason == 'the check ended it',
           f'state at 90 s: {seen.get("at90")!r}; ended by: {game3.bot.stop_reason!r}')

    # (c) paused: the limit is never looked at either
    game4 = Game(settings)
    game4.bot.set_paused(True)
    seen4 = {}

    def watch4(count):
        if game4.clock.now >= 90.0 and 'at90' not in seen4:
            seen4['at90'] = game4.bot.state
            game4.bot.stop('the check ended it')

    game4.clock.on_sleep = watch4
    game4.bot.run()
    report('4c. With a 1 minute limit, a paused session is still alive at 90 seconds',
           seen4.get('at90') == engine.PAUSED and game4.bot.stop_reason == 'the check ended it',
           f'state at 90 s: {seen4.get("at90")!r}; ended by: {game4.bot.stop_reason!r}')


# 5. Two sessions in one report
def sessions_merge():
    platform = Platform()
    service = new_service(platform)
    counts, kept = [], []
    for _ in range(2):
        service.start(test=True)
        wait_for(lambda: not service.running, 40)
        service.wait(5)
        casts = service._recorder.casts()
        counts.append([(cast['cast'], len(cast['looks'])) for cast in casts])
        kept.append([look for cast in casts for look in cast['looks']])
    names = report_names(service)
    folders = sorted({name.split('/')[1] for name in names if name.startswith('casts/')})
    clicks = service.snapshot()['clicks']
    service.shutdown()
    # The defect itself, not a sign of it: are pictures of the first session still there after the second?
    # (Counting pictures is not enough. Two sessions of the same length differ by a picture now and then.)
    left_over = sum(1 for look in kept[1] if any(look is old for old in kept[0]))
    report('5. Two sessions share cast number 1, and their pictures are merged into one cast in the report',
           left_over > 0 or len(clicks) > 1,
           f'(cast, pictures) after session 1: {counts[0]}; after session 2: {counts[1]}; '
           f"pictures of session 1 still kept after session 2: {left_over}; cast folders in the report: {folders}; "
           f'clicks on show after the second session: {len(clicks)}')


# 6. A click spotted by movement is shown as 0% sure
def movement_shown_as_zero_percent():
    platform = Platform(bite_after=(4.0, 4.5))
    service = new_service(platform, spot_bites_by='movement')
    service.start(test=True)
    wait_for(lambda: not service.running, 40)
    service.wait(5)
    clicks = service.snapshot()['clicks']
    names = [name for name in report_names(service) if name.startswith('clicked/')]
    loaded = service._detector is not None
    service.shutdown()
    shown = [{name: value for name, value in click.items() if name in ('score', 'by', 'strength')} for click in clicks[:1]]
    report('6. A click that was spotted by movement is recorded with a score of 0, which the page shows as "0% sure"',
           bool(clicks) and clicks[0]['score'] == 0 and 'by' not in clicks[0],
           f'click record: {shown}; report file: {names}')
    report('6b. Movement-only mode still loads the vision model',
           loaded, f'model loaded in a movement-only session: {loaded}')


# 7. A catch is counted whenever it right-clicks
def catch_counted_on_click():
    platform = Platform()
    # Nothing is ever looted in this game: the click lands, but there is no fish. The count still goes up.
    service = new_service(platform)
    service.start(test=True)
    wait_for(lambda: not service.running, 40)
    service.wait(5)
    snapshot = service.snapshot()
    service.shutdown()
    report('7. "Caught" goes up for every right-click; the app has no way to know a fish was caught',
           snapshot['stats'].get('looted') == 1 and snapshot['test_result'] == 'caught',
           f'stats: { {k: v for k, v in snapshot["stats"].items() if k in ("casts", "looted", "clicks", "missed")} }; '
           f'test_result: {snapshot["test_result"]!r}')


if __name__ == '__main__':
    for check in (stop_key_while_starting, picture_without_the_game_in_front, test_cast_casts_twice, time_limit,
                  sessions_merge, movement_shown_as_zero_percent, catch_counted_on_click):
        try:
            check()
        except Exception as error:  # a check that cannot run is reported, not hidden
            import traceback
            traceback.print_exc()
            report(check.__name__, False, f'the check itself failed: {type(error).__name__}: {error}')
    found = sum(1 for _, reproduced, _ in RESULTS if reproduced)
    print(f'{found} of {len(RESULTS)} reproduced in {PROJECT}')
    sys.exit(1 if found else 0)
