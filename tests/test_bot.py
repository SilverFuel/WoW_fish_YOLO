"""Starting and stopping the app: one copy at a time, a clean end however the end is asked for,
and plain words when it cannot start."""
import json
import os
import re
import signal
import socket
import subprocess
import threading
import sys
import time
import urllib.request
from pathlib import Path

import pytest

import bot
from fishbot import instance, platforms

ROOT = Path(__file__).resolve().parent.parent
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """A user profile of its own, so that no test touches the real one or a copy that is really running."""
    monkeypatch.setenv('WOW_FISH_YOLO_SETTINGS', str(tmp_path / 'profile' / 'settings.json'))
    monkeypatch.setattr(bot, 'already_running', lambda port, demo: None)
    monkeypatch.setattr(bot, 'WAIT_FOR_OTHER_COPY_SEC', 0.2)
    monkeypatch.setattr(bot, 'ASK_ITS_PAGE_EVERY_SEC', 0.05)
    return tmp_path / 'profile'


@pytest.fixture
def browser(monkeypatch):
    opened = []
    monkeypatch.setattr(bot.webbrowser, 'open', opened.append)
    return opened


def no_real_game(demo=False):
    raise platforms.UnsupportedSystem('This test never starts the real thing.')


# ----- before anything is loaded -----

def test_a_python_that_is_too_old_is_named_instead_of_failing_on_an_import(monkeypatch, capsys):
    monkeypatch.setattr(bot, 'OLDEST_PYTHON', (99, 0))

    assert bot.main(['--demo']) == 1
    said = capsys.readouterr().out
    assert 'needs Python 99.0 or newer' in said and 'Start on Windows.bat' in said


def test_check_runs_the_check_and_ends_with_its_answer(monkeypatch):
    from fishbot import selfcheck

    asked = []
    monkeypatch.setattr(selfcheck, 'main', lambda arguments: asked.append(arguments) or 7)

    assert bot.main(['--check']) == 7
    assert asked == [[]]


def test_check_really_passes_here(capsys):
    assert bot.main(['--check']) == 0
    assert 'Everything it needs is in place.' in capsys.readouterr().out


# ----- one copy at a time: the real game -----

def test_a_second_start_opens_the_page_of_the_copy_that_is_running(profile, browser, capsys):
    running = instance.claim(profile, instance.REAL)
    running.say_where('http://127.0.0.1:8950/')
    try:
        assert bot.main(['--port', '8960', '--settings', str(profile / 'other settings.json')]) == 0
    finally:
        running.release()

    # Another port and another settings file make no difference: there is one game to press keys in.
    assert browser == ['http://127.0.0.1:8950/']
    assert 'already running' in capsys.readouterr().out


def test_a_second_start_in_the_text_window_is_turned_down(profile, browser, capsys):
    running = instance.claim(profile, instance.REAL)
    running.say_where('http://127.0.0.1:8950/')
    try:
        assert bot.main(['--console']) == 1
    finally:
        running.release()

    assert 'two copies would both press keys' in capsys.readouterr().out
    assert browser == []


def test_a_copy_running_without_a_page_is_named_too(profile, browser, capsys, monkeypatch):
    monkeypatch.setattr(bot, 'WAIT_FOR_OTHER_COPY_SEC', 60)   # it must say so at once, not after waiting for a page
    console = bot.parse_arguments(['--console'])
    running, code = bot.claim_the_only_copy(console, 8765, profile / 'settings.json')   # as --console does
    assert running is not None and code is None
    try:
        assert instance.where(profile, instance.REAL) == instance.NO_PAGE
        began = time.monotonic()
        assert bot.main(['--port', '8960']) == 1
        assert time.monotonic() - began < 10
    finally:
        running.release()

    assert 'in a text window without a page' in capsys.readouterr().out
    assert browser == []


def test_a_second_start_waits_for_a_copy_that_is_still_starting(profile, browser, capsys, monkeypatch):
    # On a slow computer, or on the very first start, the first copy holds the lock for a good while before
    # its page is up. The second start used to give up after 15 seconds and call it "a text window".
    monkeypatch.setattr(bot, 'WAIT_FOR_OTHER_COPY_SEC', 30)
    running = instance.claim(profile, instance.REAL)   # the first copy: it has the lock and no page yet
    threading.Timer(1.0, running.say_where, ['http://127.0.0.1:8950/']).start()
    try:
        assert bot.main(['--port', '8960']) == 0
    finally:
        running.release()

    said = capsys.readouterr().out
    assert 'already starting in another window. Waiting for its page' in said and 'already running' in said
    assert browser == ['http://127.0.0.1:8950/']


def test_a_second_start_finds_the_page_even_when_its_address_was_never_written_down(profile, browser, capsys, monkeypatch):
    monkeypatch.setattr(bot, 'WAIT_FOR_OTHER_COPY_SEC', 30)
    asked = []

    def its_page_answers(port, demo):
        asked.append(port)
        return 'http://127.0.0.1:8960/' if len(asked) >= 3 else None   # not at first: it is still starting

    monkeypatch.setattr(bot, 'already_running', its_page_answers)
    running = instance.claim(profile, instance.REAL)   # the lock, and no address at all
    try:
        assert bot.main(['--port', '8960']) == 0
    finally:
        running.release()

    assert browser == ['http://127.0.0.1:8960/']


def test_a_second_start_does_not_wait_for_ever(profile, browser, capsys):
    running = instance.claim(profile, instance.REAL)   # the lock, and never a page
    try:
        assert bot.main(['--port', '8960']) == 1       # the profile here waits 0.2 seconds at most
    finally:
        running.release()

    said = capsys.readouterr().out
    assert 'already starting in another window, and its page is not up yet' in said and 'start it again' in said
    assert browser == []


def test_a_second_start_takes_over_when_the_first_copy_ends_before_its_page_is_up(profile, monkeypatch):
    monkeypatch.setattr(bot, 'WAIT_FOR_OTHER_COPY_SEC', 30)
    first = instance.claim(profile, instance.REAL)
    threading.Timer(1.0, first.release).start()        # it gives up while starting

    second, code = bot.claim_the_only_copy(bot.parse_arguments(['--port', '8960']), 8960, profile / 'settings.json')
    try:
        assert second is not None and code is None and not second.problem
        assert instance.is_running(profile, instance.REAL)
    finally:
        second.release()


def test_the_lock_is_let_go_of_when_the_app_cannot_start_after_all(profile, monkeypatch, capsys):
    monkeypatch.setattr(platforms, 'load', no_real_game)

    assert bot.main(['--port', '8960']) == 1

    assert 'never starts the real thing' in capsys.readouterr().out
    assert not instance.is_running(profile, instance.REAL)
    again = instance.claim(profile, instance.REAL)
    assert again is not None
    again.release()


def test_a_lock_that_cannot_be_used_does_not_keep_the_app_from_starting(profile, monkeypatch, capsys):
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('a file where the folder should be')
    monkeypatch.setattr(platforms, 'load', no_real_game)

    assert bot.main(['--port', '8960']) == 1  # it got as far as loading the game, which this test stops

    said = capsys.readouterr().out
    assert 'could not make sure this is the only copy' in said and 'never starts the real thing' in said


# ----- one copy at a time: the pretend game -----

def test_the_pretend_game_is_one_copy_for_each_port(profile):
    arguments = bot.parse_arguments(['--demo', '--port', '8950'])

    first, code = bot.claim_the_only_copy(arguments, 8950, profile / 'settings.json')
    try:
        assert first is not None and code is None
        assert instance.is_running(profile, instance.demo_name(8950))
        assert not instance.is_running(profile, instance.REAL)  # the real game may still be started

        next_door = bot.parse_arguments(['--demo', '--port', '8951'])
        other_port, code = bot.claim_the_only_copy(next_door, 8951, profile / 'settings.json')
        assert other_port is not None and code is None
        other_port.release()
    finally:
        first.release()


@pytest.mark.parametrize('arguments, port', [(['--demo', '--console'], 8950), (['--demo', '--port', '0'], 0)])
def test_the_pretend_game_takes_no_lock_where_it_cannot_collide(profile, arguments, port):
    assert bot.claim_the_only_copy(bot.parse_arguments(arguments), port, profile / 'settings.json') == (None, None)
    assert not instance.any_running(profile)


# ----- a part that is missing or broken -----

def test_a_missing_part_is_named_and_a_fresh_set_up_is_asked_for(profile, monkeypatch, tmp_path, capsys):
    def no_cv2(demo=False):
        raise ModuleNotFoundError("No module named 'cv2'", name='cv2')

    environment = tmp_path / '.venv'
    environment.mkdir()
    (environment / 'requirements.installed').write_text('mss==10.2.0\n')
    monkeypatch.setattr(platforms, 'load', no_cv2)
    monkeypatch.setattr(bot, 'environment_folder', lambda: environment)

    assert bot.main(['--demo', '--port', '0']) == 1

    said = capsys.readouterr().out
    assert 'a part it needs is missing or broken (cv2' in said and 'Traceback' not in said
    assert 'Double-click the starter again' in said and 'docs/install.md' in said
    assert not (environment / 'requirements.installed').exists()  # so the starter builds a fresh one


def test_without_an_environment_of_its_own_it_points_at_the_check_instead(profile, monkeypatch, capsys):
    def no_cv2(demo=False):
        raise ModuleNotFoundError("No module named 'cv2'", name='cv2')

    monkeypatch.setattr(platforms, 'load', no_cv2)
    monkeypatch.setattr(bot, 'environment_folder', lambda: None)

    assert bot.main(['--demo', '--port', '0']) == 1

    said = capsys.readouterr().out
    assert 'python bot.py --check' in said and 'Double-click the starter' not in said


def test_trouble_that_is_not_a_missing_part_does_not_throw_the_set_up_away(profile, monkeypatch, tmp_path, capsys):
    def odd(demo=False):
        raise RuntimeError('something else entirely')

    environment = tmp_path / '.venv'
    environment.mkdir()
    (environment / 'requirements.installed').write_text('mss==10.2.0\n')
    monkeypatch.setattr(platforms, 'load', odd)
    monkeypatch.setattr(bot, 'environment_folder', lambda: environment)

    assert bot.main(['--demo', '--port', '0']) == 1

    assert 'python bot.py --check' in capsys.readouterr().out
    assert (environment / 'requirements.installed').exists()


def test_the_set_up_is_told_once_the_app_is_up(monkeypatch, tmp_path):
    monkeypatch.setattr(bot, 'environment_folder', lambda: tmp_path)
    bot.note_that_it_started()
    assert (tmp_path / 'started-ok').exists()

    monkeypatch.setattr(bot, 'environment_folder', lambda: tmp_path / 'gone')
    bot.note_that_it_started()  # nowhere to write it: never in the way of starting

    monkeypatch.setattr(bot, 'environment_folder', lambda: None)
    bot.note_that_it_started()


# ----- being asked to end -----

class Service:
    """Just enough of the real service to see what the text window does with it."""

    def __init__(self, problems=(), wait_raises=None):
        self.problems = list(problems)
        self.wait_raises = wait_raises
        self.running = False
        self.reasons = []
        self.shut_down = False

    def start(self, practice=False):
        self.running = not self.problems
        return self.problems

    def wait(self, seconds):
        if self.wait_raises is not None:
            raise self.wait_raises

    def stop(self, reason='Stopped.'):
        self.reasons.append(reason)
        self.running = False

    def shutdown(self):
        self.shut_down = True
        self.running = False


@pytest.fixture
def no_environment(monkeypatch):
    monkeypatch.setattr(bot, 'environment_folder', lambda: None)


def test_being_asked_to_end_raises_in_the_main_thread_and_is_undone_afterwards():
    before = signal.getsignal(signal.SIGTERM)

    undo = bot.stop_when_asked_to_end(Service())
    try:
        with pytest.raises(bot.StopAsked):
            signal.raise_signal(signal.SIGTERM)
            time.sleep(5)  # the request arrives between two steps of Python
    finally:
        undo()

    assert signal.getsignal(signal.SIGTERM) is before


def test_the_text_window_stops_fishing_when_the_system_asks_it_to_end(no_environment):
    service = Service(wait_raises=bot.StopAsked())

    assert bot.run_console(service, practice=False) == 0

    assert service.reasons == ['Stopped: the app is closing.'] and service.shut_down


def test_the_text_window_stops_fishing_on_ctrl_c(no_environment):
    service = Service(wait_raises=KeyboardInterrupt())

    assert bot.run_console(service, practice=False) == 0

    assert service.reasons == ['Stopped with CTRL+C.'] and service.shut_down


def test_the_text_window_shuts_the_service_down_even_when_something_unexpected_ends_the_wait(no_environment):
    service = Service(wait_raises=RuntimeError('unexpected'))

    with pytest.raises(RuntimeError):
        bot.run_console(service, practice=False)

    assert service.shut_down


def test_the_text_window_says_what_is_in_the_way_of_starting(no_environment, capsys):
    service = Service(problems=['Choose the key you cast with first.'])

    assert bot.run_console(service, practice=False) == 1
    assert 'Choose the key you cast with first.' in capsys.readouterr().out


# ----- the real thing, as separate processes -----

def free_port():
    probe = socket.socket()
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def start(port, folder):
    environment = dict(os.environ, WOW_FISH_YOLO_SETTINGS=str(folder / 'settings.json'), PYTHONUNBUFFERED='1')
    return subprocess.Popen([sys.executable, str(ROOT / 'bot.py'), '--demo', '--no-browser', '--port', str(port)],
                            cwd=ROOT, env=environment, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def hello(port, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with DIRECT.open(f'http://127.0.0.1:{port}/api/hello', timeout=2) as response:
                return json.loads(response.read().decode('utf-8'))
        except (OSError, ValueError):
            time.sleep(0.2)
    return None


def press_quit(port):
    with DIRECT.open(f'http://127.0.0.1:{port}/', timeout=5) as response:
        token = re.search(r'name="fishbot-token" content="([^"]+)"', response.read().decode('utf-8')).group(1)
    request = urllib.request.Request(f'http://127.0.0.1:{port}/api/quit', data=b'{}',
                                     headers={'X-Fishbot-Token': token, 'Content-Type': 'application/json'})
    DIRECT.open(request, timeout=5).close()


def finish(process):
    """What a process printed, once it has ended. Kills one that will not end."""
    try:
        said, _ = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        said, _ = process.communicate()
        pytest.fail(f'it did not end:\n{said}')
    return said


def test_two_starts_at_the_same_moment_give_one_running_copy(tmp_path):
    port = free_port()
    began = time.monotonic()
    both = [start(port, tmp_path), start(port, tmp_path)]
    try:
        assert hello(port) == {'app': 'wow-fish-yolo', 'demo': True}

        deadline = time.monotonic() + 60
        while all(process.poll() is None for process in both) and time.monotonic() < deadline:
            time.sleep(0.1)
        ended = [process for process in both if process.poll() is not None]
        still_running = [process for process in both if process.poll() is None]
        assert len(ended) == 1 and len(still_running) == 1, 'one of the two should have stepped aside'

        said = finish(ended[0])
        after = f'after {time.monotonic() - began:.1f} s it said: {said}'
        assert ended[0].returncode == 0, after
        assert 'already running' in said and f'http://127.0.0.1:{port}/' in said, after
        assert hello(port + 1, seconds=1) is None  # and it did not open a page of its own next door

        press_quit(port)
        said = finish(still_running[0])
        assert still_running[0].returncode == 0 and 'WoW Fish YOLO is running.' in said
    finally:
        for process in both:
            if process.poll() is None:
                process.kill()
            process.stdout.close()

    assert not instance.any_running(tmp_path)
    assert instance.where(tmp_path, instance.demo_name(port)) == ''


def test_what_it_says_shows_at_once_even_when_it_is_not_said_to_a_window(tmp_path):
    # Sent to a file or to another program, Python keeps lines back until there are many of them.
    # "WoW Fish YOLO is running" then only showed when the app ended.
    port = free_port()
    environment = dict(os.environ, WOW_FISH_YOLO_SETTINGS=str(tmp_path / 'settings.json'))
    environment.pop('PYTHONUNBUFFERED', None)
    with open(tmp_path / 'said.txt', 'w', encoding='utf-8') as output:
        process = subprocess.Popen([sys.executable, str(ROOT / 'bot.py'), '--demo', '--no-browser', '--port', str(port)],
                                   cwd=ROOT, env=environment, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
    try:
        assert hello(port) is not None
        deadline = time.monotonic() + 10
        while 'Keep this window open' not in (tmp_path / 'said.txt').read_text(encoding='utf-8') and time.monotonic() < deadline:
            time.sleep(0.1)
        said_while_running = (tmp_path / 'said.txt').read_text(encoding='utf-8')
        assert process.poll() is None
        assert 'WoW Fish YOLO is running.' in said_while_running and f'http://127.0.0.1:{port}/' in said_while_running

        press_quit(port)
        assert process.wait(timeout=60) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


@pytest.mark.skipif(sys.platform == 'win32', reason='Windows has no way to ask another process to end politely from here')
def test_it_ends_cleanly_when_the_system_asks_it_to(tmp_path):
    port = free_port()
    process = start(port, tmp_path)
    try:
        assert hello(port) is not None
        assert instance.is_running(tmp_path, instance.demo_name(port))

        process.send_signal(signal.SIGTERM)
        said = finish(process)

        assert process.returncode == 0 and 'Traceback' not in said
        assert hello(port, seconds=1) is None
        assert not instance.is_running(tmp_path, instance.demo_name(port))
        assert instance.where(tmp_path, instance.demo_name(port)) == ''
    finally:
        if process.poll() is None:
            process.kill()
        process.stdout.close()
