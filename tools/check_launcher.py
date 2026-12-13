"""Start WoW Fish YOLO the way a person would, by its starter, and check what happens.

    python tools/check_launcher.py [--port 8947]

Six situations, on whatever system this runs on (on Linux the Mac starter is run with bash):

  1. No Python on the computer: the starter says which Python to get.
  2. Only a Python that is too new: the starter tries it, and says so when set-up fails.
  3. The normal case, with the starter double-clicked twice: it is set up once, the page comes up,
     the second start only points at the page, Quit ends it.
  4. An update that cannot be installed: the set-up that works is left alone, and the app starts with it.
  5. A set-up that is cut off half way: the old one still works afterwards.
  6. An update that works: the old set-up is kept until the app has started with the new one.

The first two run in a throwaway copy with a pretend Python, so nothing is installed for them.
The others run in a throwaway copy of the whole app, in a folder with a space in its name, and
include the real set-up, which downloads about 100 MB and takes a few minutes. Nothing is written
to the folder this is run from, or to your own settings. The GitHub workflow runs this on Windows
and macOS.
"""
import argparse
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == 'win32'
STARTER = 'Start on Windows.bat' if WINDOWS else 'Start on Mac.command'
SHELL = os.environ.get('ComSpec', 'cmd.exe') if WINDOWS else shutil.which('bash')
PORT = 8947  # the copy under test serves its page here; --port chooses another
WAIT_FOR_PAGE_SEC = 900
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
NOT_COPIED = shutil.ignore_patterns('.git', '.venv*', '__pycache__', '.pytest_cache', 'node_modules', '.idea', 'setup-log.txt')

# Stands in for a Python that is newer than anything the app's parts are built for. It runs the
# app's real set-up, told that it is Python 3.15 and with pip finding nothing made for it.
PRETEND_PYTHON = """import os
import sys
arguments = sys.argv[1:]
if arguments[:1] == ['-c']:
    sys.version_info = (3, 15, 0, 'final', 0)
    exec(arguments[1])
    sys.exit(0)
if arguments[:2] == ['-m', 'fishbot.install']:
    sys.path.insert(0, os.getcwd())
    from fishbot import install

    def nothing_made_for_it(python, root, log):
        printed = 'ERROR: No matching distribution found for onnxruntime==1.32.0'
        log.append(printed)
        raise install.SetupFailed(install.explain(printed))

    install.python_version = lambda: (3, 15)
    install.install_into = nothing_made_for_it
    sys.exit(install.main())
sys.exit(1)
"""


def starter(folder, *extra):
    return [SHELL, '/c', str(folder / STARTER), *extra] if WINDOWS else [SHELL, str(folder / STARTER), *extra]


def say(passed, text):
    print(f'{"PASS" if passed else "FAIL"}  {text}', flush=True)
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::{"notice" if passed else "error"} title=Starter ({sys.platform})::{"PASS" if passed else "FAIL"} {text}', flush=True)
    return passed


def one_line(text):
    return ' '.join(text.split())


# ----- the two situations where it cannot start -----

def bare_copy(folder):
    """The starter and what it hands over to, with no set-up done."""
    folder.mkdir()
    for name in (STARTER, 'requirements.txt', 'requirements-setup.txt'):
        shutil.copy2(ROOT / name, folder / name)
    shutil.copytree(ROOT / 'fishbot', folder / 'fishbot', ignore=shutil.ignore_patterns('__pycache__', 'web', 'assets'))
    return folder


def search_path(folder, with_pretend_python):
    """A PATH with the system's own tools and no Python, or only the pretend one."""
    programs = folder / 'programs'
    programs.mkdir()
    if WINDOWS:
        system = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32')
        if with_pretend_python:
            (programs / 'pretend_python.py').write_text(PRETEND_PYTHON)
            (programs / 'python.bat').write_text(f'@"{sys.executable}" "{programs / "pretend_python.py"}" %*\r\n')
        return os.pathsep.join([str(programs), system])

    for tool in ('dirname', 'uname'):
        (programs / tool).symlink_to(shutil.which(tool))
    if with_pretend_python:
        (programs / 'pretend_python.py').write_text(PRETEND_PYTHON)
        pretend = programs / 'python3'
        pretend.write_text(f'#!/bin/bash\nexec "{sys.executable}" "{programs / "pretend_python.py"}" "$@"\n')
        pretend.chmod(0o755)
    return str(programs)


def cannot_start(with_pretend_python, expected, description):
    with tempfile.TemporaryDirectory() as temporary:
        folder = bare_copy(Path(temporary) / 'copy')
        environment = dict(os.environ, PATH=search_path(Path(temporary), with_pretend_python),
                           WOW_FISH_YOLO_SETTINGS=str(Path(temporary) / 'profile' / 'settings.json'))
        result = subprocess.run(starter(folder), cwd=folder, env=environment, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=300)
        output = result.stdout + result.stderr
        said = one_line(output)
        passed = (result.returncode == 1 and all(text in said for text in expected) and 'Traceback' not in output
                  and not (folder / '.venv').exists())
        if not passed:
            print(output, flush=True)
        return say(passed, f'{description} (exit code {result.returncode}): {said[:400]!r}')


# ----- with the whole app -----

def address():
    return f'http://127.0.0.1:{PORT}/'


def run_options():
    return ('--demo', '--no-browser', '--port', str(PORT))


def port_is_taken():
    try:
        socket.create_connection(('127.0.0.1', PORT), timeout=2).close()
    except OSError:
        return False
    return True


def fetch(path, data=None, headers=None):
    request = urllib.request.Request(address() + path, data=data, headers=headers or {})
    with DIRECT.open(request, timeout=5) as response:
        return response.read().decode('utf-8')


def end_with_everything_it_started(process):
    """Cut a starter off the hard way, the way a power cut or a closed window would."""
    if WINDOWS:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()


class Window:
    """One double-click of the starter: its process, and what it printed."""

    def __init__(self, copy, name):
        self.output = copy.temporary / f'{name}.txt'
        with open(self.output, 'w', encoding='utf-8') as output:
            self.process = subprocess.Popen(starter(copy.folder, *run_options()), cwd=copy.folder, env=copy.environment,
                                            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                            start_new_session=not WINDOWS)

    def said(self):
        return self.output.read_text(encoding='utf-8', errors='replace')

    def ended(self):
        return self.process.poll() is not None


class Copy:
    """A throwaway copy of the app, with a user profile of its own."""

    def __init__(self, temporary):
        self.temporary = Path(temporary)
        self.folder = self.temporary / 'WoW Fish YOLO copy'
        shutil.copytree(ROOT, self.folder, ignore=NOT_COPIED)
        self.environment = dict(os.environ, WOW_FISH_YOLO_SETTINGS=str(self.temporary / 'profile' / 'settings.json'))
        self.pinned = self.folder / 'requirements.txt'
        self.in_use = self.folder / '.venv'
        self.windows = []
        self.window = None  # the one the app runs in

    def python(self):
        return self.in_use / ('Scripts/python.exe' if WINDOWS else 'bin/python')

    def installed_list(self):
        try:
            return (self.in_use / 'requirements.installed').read_text(encoding='utf-8')
        except OSError:
            return None

    def start(self):
        """Double-click the starter. Returns as soon as it is running."""
        self.window = Window(self, f'window {len(self.windows) + 1}')
        self.windows.append(self.window)
        return self.window

    def said(self):
        return self.window.said()

    def wait_for_page(self, windows=None):
        """What the page answers to hello, or None if every starter ended or the time ran out. And how long it took."""
        windows = windows or [self.window]
        started = time.monotonic()
        hello = None
        while hello is None and not all(window.ended() for window in windows) and time.monotonic() - started < WAIT_FOR_PAGE_SEC:
            try:
                hello = json.loads(fetch('api/hello'))
            except (OSError, ValueError):
                time.sleep(1)
        return hello, time.monotonic() - started

    def press_quit(self):
        """Press Quit on the page. Returns the starter's exit code, or None if it did not end."""
        token = re.search(r'name="fishbot-token" content="([^"]+)"', fetch(''))
        fetch('api/quit', data=b'{}', headers={'X-Fishbot-Token': token.group(1), 'Content-Type': 'application/json'})
        try:
            return self.window.process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            return None

    def check(self):
        """Run the app's own check with the set-up in use."""
        return subprocess.run([str(self.python()), 'bot.py', '--check'], cwd=self.folder, env=self.environment,
                              capture_output=True, text=True, timeout=300)

    def tidy_up(self):
        for window in self.windows:
            if not window.ended():
                end_with_everything_it_started(window.process)


def is_the_app(hello):
    return hello is not None and hello.get('app') == 'wow-fish-yolo' and hello.get('demo') is True


def comes_up(copy, description, expected=()):
    """Start the copy, wait for its page, and check what the starter said on the way."""
    copy.start()
    hello, took = copy.wait_for_page()
    said = one_line(copy.said())
    passed = is_the_app(hello) and all(text in said for text in expected) and 'Traceback' not in said
    if not passed:
        print(copy.said(), flush=True)
    return say(passed, f'{description} (the page answered {hello} after {took:.0f} s): {said[:500]!r}')


def quits(copy, description='Quit ends the starter cleanly'):
    code = copy.press_quit()
    return say(code == 0, f'{description} (exit code {code})')


def the_first_start(copy):
    """The normal case, started the way an impatient person does: the starter double-clicked twice."""
    both = [copy.start(), copy.start()]
    hello, took = copy.wait_for_page(both)
    came_up = say(is_the_app(hello),
                  f'the starter sets everything up and brings the page up (the page answered {hello} after {took:.0f} s)')
    if not came_up:
        for window in both:
            print(window.said(), flush=True)
        return False

    deadline = time.monotonic() + 120
    while not any(window.ended() for window in both) and time.monotonic() < deadline:
        time.sleep(0.5)
    stepped_aside = [window for window in both if window.ended()]
    kept_running = [window for window in both if not window.ended()]
    everything_said = one_line(' '.join(window.said() for window in both))
    one_copy = (len(stepped_aside) == 1 and len(kept_running) == 1 and stepped_aside[0].process.returncode == 0
                and 'already running' in stepped_aside[0].said() and address() in stepped_aside[0].said())
    ok = say(one_copy, 'started twice at the same moment, one copy runs and the other only points at its page: '
                       f'{everything_said[:700]!r}')
    if not one_copy:
        for number, window in enumerate(both, 1):
            print(f'--- window {number} ({"ended with code " + str(window.process.returncode) if window.ended() else "still running"}) said:')
            print(window.said(), flush=True)
        return False
    copy.window = kept_running[0]
    ok &= say(everything_said.count('1 of 3') == 1 and everything_said.count('Done.') == 1 and 'Traceback' not in everything_said
              and all(text in everything_said for text in ('Setting up WoW Fish YOLO', '3 of 3', 'WoW Fish YOLO is running.')),
              'and it was set up once, not twice')

    page = fetch('')
    ok &= say('name="fishbot-token"' in page and 'WoW Fish YOLO' in page, 'the page itself is served')
    ok &= say((copy.in_use / 'started-ok').exists() and copy.installed_list() == copy.pinned.read_text(encoding='utf-8'),
              'the set-up carries the list it was built from, and the mark that the app has started with it')

    again = subprocess.run(starter(copy.folder, *run_options()), cwd=copy.folder, env=copy.environment, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=300)
    ok &= say(again.returncode == 0 and 'already running' in again.stdout and address() in again.stdout,
              f'starting it again later only points at the page too: {one_line(again.stdout)!r}')
    ok &= quits(copy)

    check = copy.check()
    ok &= say(check.returncode == 0 and 'Everything it needs is in place.' in check.stdout and 'PROBLEM' not in check.stdout,
              f'its own check passes in the set-up the starter made: {one_line(check.stdout)[-200:]!r}')
    return ok


def an_update_that_cannot_be_installed(copy, good_list):
    impossible, changed = re.subn(r'(?m)^mss==\S+', 'mss==999.0', good_list)
    copy.pinned.write_text(impossible, encoding='utf-8')

    ok = say(changed == 1, 'the list of parts now asks for a version that does not exist')
    ok &= comes_up(copy, 'an update that cannot be installed leaves the app starting with the set-up that worked',
                   ['Updating what WoW Fish YOLO needs', 'Setting up did not finish', 'setup-log.txt',
                    'Starting with the set-up that worked before', 'WoW Fish YOLO is running.'])
    if not ok:
        return False
    ok &= say(copy.installed_list() == good_list and (copy.folder / 'setup-log.txt').exists(),
              'the set-up in use is still the one from before, and the details of the failure were written down')
    ok &= quits(copy)
    return ok


def a_set_up_that_is_cut_off(copy, good_list, next_list):
    copy.pinned.write_text(next_list, encoding='utf-8')
    being_built = copy.folder / '.venv-new'

    window = copy.start()
    started = time.monotonic()
    while '2 of 3' not in window.said() and not window.ended() and time.monotonic() - started < 300:
        time.sleep(0.05)
    time.sleep(1)  # into the download
    end_with_everything_it_started(window.process)
    time.sleep(3)  # Windows lets go of a killed program's files a moment later

    ok = say(being_built.exists() and not (being_built / 'requirements.installed').exists(),
             f'the set-up was cut off with the new one half built: {one_line(copy.said())[:300]!r}')
    check = copy.check()
    ok &= say(check.returncode == 0 and copy.installed_list() == good_list,
              'the set-up from before was not touched and still passes its check')
    return ok


def an_update_that_works(copy, next_list):
    ok = comes_up(copy, 'the next start clears the half-built one away and finishes the update',
                  ['Updating what WoW Fish YOLO needs', '3 of 3', 'Done.', 'WoW Fish YOLO is running.'])
    if not ok:
        return False
    ok &= say(copy.installed_list() == next_list and (copy.folder / '.venv-previous').is_dir()
              and not (copy.folder / '.venv-new').exists(),
              'the new set-up is in use, and the one from before is kept beside it for now')
    ok &= quits(copy)

    ok &= comes_up(copy, 'the start after that has nothing to set up', ['WoW Fish YOLO is running.'])
    ok &= say('Setting up' not in copy.said() and 'Updating' not in copy.said() and not (copy.folder / '.venv-previous').exists(),
              'and the set-up from before is cleared away, now that the app has started with the new one')
    ok &= quits(copy)
    return ok


def with_the_whole_app():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        copy = Copy(temporary)
        good_list = copy.pinned.read_text(encoding='utf-8')
        next_list = good_list + '\n# A change, as a new version of the app would bring.\n'
        try:
            return (the_first_start(copy)
                    and an_update_that_cannot_be_installed(copy, good_list)
                    and a_set_up_that_is_cut_off(copy, good_list, next_list)
                    and an_update_that_works(copy, next_list))
        finally:
            copy.tidy_up()


def main():
    global PORT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=PORT, help=f'port for the page of the copy under test (default {PORT})')
    PORT = parser.parse_args().port

    if SHELL is None:
        print('bash is needed to run the Mac starter here.')
        return 1
    if port_is_taken():
        print(f'Something already uses port {PORT} on this computer, so the copy under test could not be told apart '
              'from it. Choose a free one with --port.')
        return 1

    ok = cannot_start(False, ['needs Python 3.13', 'python.org'], 'with no Python it says which one to get')
    if sys.platform == 'darwin' and platform.machine() == 'x86_64':
        # One of the parts is not made for newer Pythons on these Macs at all, so it does not even try.
        too_new = ['Intel chip', 'this is Python 3.15', 'python.org', 'install.md']
    else:
        too_new = ['Setting up did not finish', 'It used Python 3.15', 'Python 3.13 is known to work', 'install.md']
    ok &= cannot_start(True, too_new, 'with only a too-new Python it says so')
    ok &= with_the_whole_app()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
