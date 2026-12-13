"""Sets up what WoW Fish YOLO needs, and keeps a set-up that works until a new one has proved itself.

The starters run this with the Python they found, before the app itself:

    python -m fishbot.install

Everything the app needs goes into a folder of its own beside the app, ``.venv``, at the exact
versions listed in requirements.txt. When that list changes, which a new version of the app does,
the new set-up is built in a second folder, ``.venv-new``, and checked there. Only when it works
does it take the place of the old one. The old one is kept as ``.venv-previous`` until the app
has started once with the new one. If building or checking fails, the old set-up is left exactly
as it was, and the app starts with it as long as it still fits this version of the app. And if
the app itself is put back to the version from before, the set-up from before is put back with it.

This file uses nothing but Python itself, because it runs before anything has been installed.
It ends with 0 when ``.venv`` is ready to start the app, and with 1 when it is not; why is printed.
"""
from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLDEST, NEWEST_KNOWN, NEWEST_ON_INTEL_MAC = (3, 11), (3, 14), (3, 13)
# The pinned picture-handling part (opencv-python-headless 5.1) is only made for this macOS and newer,
# and it is the oldest one the tests run on. Keep it in step with requirements.in.
OLDEST_MACOS = 15
CURRENT, NEW, PREVIOUS = '.venv', '.venv-new', '.venv-previous'
PINNED, SETUP_PINS = 'requirements.txt', 'requirements-setup.txt'
STAMP = 'requirements.installed'  # a copy of the list an environment was built from, written once it has passed its check
STARTED = 'started-ok'            # written by the app itself once it is up and running from an environment
LOG = 'setup-log.txt'
SETTING_UP = '.venv-setup'        # the name of the lock that keeps two starters from setting up at the same time
MOVE_ATTEMPTS = 10
MOVE_PAUSE_SEC = 0.5
WAIT_FOR_OTHER_SET_UP_SEC = 1.0
GET_PYTHON = 'Get Python 3.13 from https://www.python.org/downloads/'
MORE_HELP = 'More help: docs/install.md'

# What pip prints when the trouble is the connection rather than the parts themselves.
NETWORK_SIGNS = ('Retrying (Retry', 'ConnectionError', 'ConnectTimeout', 'ReadTimeout', 'Name or service not known',
                 'nodename nor servname', 'getaddrinfo failed', 'Temporary failure in name resolution', 'ProxyError',
                 'SSLError', 'Connection aborted', 'Connection reset', 'Connection refused', 'Network is unreachable',
                 'Could not fetch URL', 'timed out')


class SetupFailed(Exception):
    """Setting up could not finish. The message is written for the person at the computer."""


# ----- this Python -----

def python_version():
    return sys.version_info[:2]


def is_intel_mac():
    return sys.platform == 'darwin' and platform.machine() == 'x86_64'


def is_64_bit():
    return sys.maxsize > 2 ** 32


def python_problem():
    """Why this Python cannot be used, in words; '' if it can."""
    version = python_version()
    shown = f'Python {version[0]}.{version[1]}'
    if version < OLDEST:
        return f'WoW Fish YOLO needs Python {OLDEST[0]}.{OLDEST[1]} or newer, and this is {shown}. {GET_PYTHON}'
    if not is_64_bit():
        return f'This is a 32-bit {shown}, and WoW Fish YOLO needs a 64-bit one. {GET_PYTHON}'
    if is_intel_mac() and version > NEWEST_ON_INTEL_MAC:
        return (f'On a Mac with an Intel chip it needs Python 3.11, 3.12 or 3.13, and this is {shown}: '
                f'one of its parts is no longer made for anything newer there. {GET_PYTHON}')
    return ''


def macos_version():
    """The version of macOS, such as '15.1'; '' on anything that is not a Mac."""
    return platform.mac_ver()[0] if sys.platform == 'darwin' else ''


def system_problem():
    """Why the pinned parts cannot be installed on this system, in words; '' if they can."""
    version = macos_version()
    if not version:
        return ''
    try:
        major = int(version.split('.')[0])
    except ValueError:
        return ''  # if the Mac will not say, let the download decide
    if version.startswith('10.16'):
        return ''  # what a Python built for old Macs calls every newer macOS: it cannot tell, so neither can this
    if major < OLDEST_MACOS:
        return (f'On a Mac it needs macOS {OLDEST_MACOS} or newer, and this Mac has macOS {version}: '
                'the parts it uses are no longer made for older ones.')
    return ''


# ----- environments -----

def python_in(environment):
    return Path(environment) / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def runs(python):
    """Whether this Python still starts. The Python an environment was made from may have been removed since."""
    try:
        return subprocess.run([str(python), '-c', 'import sys'], capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _same(first, second):
    try:
        return Path(first).read_bytes() == Path(second).read_bytes()
    except OSError:
        return False


def ready(environment, root):
    """Whether an environment was built from the current list, passed its check, and still starts."""
    return _same(Path(environment) / STAMP, Path(root) / PINNED) and runs(python_in(environment))


def fits(python, root, strict):
    """Run the app's own check inside an environment. Returns (whether it passed, what it said).

    ``strict`` insists on exactly the pinned versions, which is right for a new set-up. Without it
    the question is only whether the environment still fits this version of the app.
    """
    command = [str(python), '-m', 'fishbot.selfcheck'] + (['--strict'] if strict else [])
    try:
        result = subprocess.run(command, cwd=str(root), capture_output=True, text=True, errors='replace', timeout=600)
    except (OSError, subprocess.SubprocessError) as error:
        return False, f'The check could not run ({type(error).__name__}: {error}).'
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def remove(folder):
    """Delete a folder and everything in it, read-only files included. Raises OSError if it cannot."""
    def make_writable_and_retry(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)

    folder = Path(folder)
    if folder.is_symlink() or folder.is_file():
        folder.unlink()
    elif folder.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=make_writable_and_retry)
        else:
            shutil.rmtree(folder, onerror=make_writable_and_retry)


def move(source, target):
    """Rename a folder. Tried a few times: on Windows a virus scanner can hold a file for a moment."""
    for attempt in range(MOVE_ATTEMPTS):
        try:
            os.rename(source, target)
            return
        except PermissionError:
            if attempt == MOVE_ATTEMPTS - 1:
                raise
            time.sleep(MOVE_PAUSE_SEC)


# ----- building a new environment -----

def _run(command, root, log):
    log.append('> ' + ' '.join(str(part) for part in command))
    try:
        result = subprocess.run([str(part) for part in command], cwd=str(root), capture_output=True, text=True, errors='replace')
    except OSError as error:
        log.append(f'{type(error).__name__}: {error}')
        return 1, str(error)
    output = (result.stdout + result.stderr).strip()
    log.append(output)
    return result.returncode, output


def explain(output):
    """Turn what pip printed into one plain sentence about what went wrong."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith('ERROR')]
    decisive = '\n'.join(errors) or output  # pip's own last word, when it gave one
    if 'No space left' in decisive or 'Errno 28' in decisive or 'not enough space' in decisive.lower():
        return 'There is not enough room on the disk for it. It needs about 400 MB, and as much again while it updates.'
    if 'Permission denied' in decisive or 'Access is denied' in decisive or 'PermissionError' in decisive:
        return ('It was not allowed to write its files. Move the WoW Fish YOLO folder to a place of your own, '
                'such as Documents, and try again.')
    # Asked before "no matching distribution": with no connection pip finds no versions at all, and says that too.
    if any(sign in output for sign in NETWORK_SIGNS):
        return 'It could not download what it needs. Check your internet connection, then double-click the starter again.'
    if 'No matching distribution found' in output or 'Could not find a version' in output:
        which = next((line for line in errors if 'No matching distribution' in line), errors[-1] if errors else '')
        return f'One of the parts it needs is not available for this Python on this system. ({which})'
    return ' '.join((errors or lines)[-2:]) or 'pip ended without saying why.'


def make_environment(folder, root, log):
    code, output = _run([sys.executable, '-m', 'venv', folder], root, log)
    if code or not python_in(folder).exists():
        raise SetupFailed(f'This Python could not make the folder for it. {explain(output)}')


def install_into(python, root, log):
    """Install the pinned tools first, then the pinned parts with them. Nothing here is left to float."""
    quiet = ['-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '--progress-bar', 'off']
    steps = [quiet + ['--constraint', SETUP_PINS, 'pip'],
             quiet + ['--build-constraint', SETUP_PINS, '-r', PINNED]]
    for step in steps:
        code, output = _run([python] + step, root, log)
        if code:
            raise SetupFailed(explain(output))


def build(root, log, say):
    """Build ``.venv-new`` from the pinned list and check it. Raises SetupFailed; touches nothing else."""
    new = Path(root) / NEW
    try:
        remove(new)  # whatever a run that was cut off left half built
        new.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SetupFailed(f'It could not clear out an unfinished set-up in {NEW} ({error.strerror or error}).') from None

    say('  1 of 3  Making a place for it...')
    make_environment(new, root, log)
    say('  2 of 3  Downloading what it needs. This is the slow part...')
    install_into(python_in(new), root, log)
    say('  3 of 3  Checking that it works...')
    passed, said = fits(python_in(new), root, strict=True)
    log.append(said)
    if not passed:
        problems = [line for line in said.splitlines() if line.startswith('PROBLEM')] or said.splitlines()[-3:]
        raise SetupFailed('What was installed did not pass its own check. ' + ' '.join(problems))
    shutil.copyfile(Path(root) / PINNED, new / STAMP)


def swap(root):
    """Put the checked ``.venv-new`` in place of ``.venv``, keeping the old one as ``.venv-previous``."""
    current, new, previous = (Path(root) / name for name in (CURRENT, NEW, PREVIOUS))
    if not current.exists():
        move(new, current)
        return
    remove(previous)
    move(current, previous)
    try:
        move(new, current)
    except OSError:
        move(previous, current)  # put the old one back rather than leave nothing
        raise


def recover(root):
    """Undo what a swap that was cut off half way left behind: the old set-up moved aside, nothing in its place."""
    current, new, previous = (Path(root) / name for name in (CURRENT, NEW, PREVIOUS))
    if not current.exists() and previous.exists() and not ready(new, root):
        move(previous, current)


def go_back(root):
    """Put ``.venv-previous`` back in place of ``.venv``. For when the app was put back to the version from before."""
    current, new, previous = (Path(root) / name for name in (CURRENT, NEW, PREVIOUS))
    remove(new)
    if current.exists():
        move(current, new)  # out of the way; it is cleared away once the one from before is in place
    try:
        move(previous, current)
    except OSError:
        if new.exists() and not current.exists():
            move(new, current)
        raise


def tidy(root):
    """With a working set-up in place, clear away what is no longer needed. Never in the way of starting."""
    current, new, previous = (Path(root) / name for name in (CURRENT, NEW, PREVIOUS))
    try:
        if previous.exists() and (current / STARTED).exists():
            remove(previous)  # the app has started with the new set-up, so the old one has done its job
        if new.exists():
            remove(new)
    except OSError:
        pass


def app_is_running():
    """Whether a copy of the app is running right now, and so is using the set-up that is in place."""
    try:
        from fishbot import instance
        from fishbot.settings import default_path

        return instance.any_running(default_path().parent)
    except Exception:  # not being able to tell must never stop a set-up
        return False


def one_set_up_at_a_time(root, say):
    """Wait until no other starter is setting up in this folder, then hold the lock for it.

    Double-clicking the starter twice must not have two set-ups building in the same folder.
    Returns something to ``release()`` when done. Where locks cannot be used at all, setting up goes ahead without one.
    """
    try:
        from fishbot import instance
    except Exception:  # never in the way of setting up
        return None

    waiting = False
    while True:
        claim = instance.claim(root, SETTING_UP)
        if claim is not None:
            return claim
        if not waiting:
            say('Another window is already setting up WoW Fish YOLO here. Waiting for it to finish...')
            waiting = True
        time.sleep(WAIT_FOR_OTHER_SET_UP_SEC)


def _write_log(root, log):
    try:
        (Path(root) / LOG).write_text(
            f'WoW Fish YOLO set-up, {time.strftime("%Y-%m-%d %H:%M:%S")}\n'
            f'Python {sys.version.split()[0]} at {sys.executable} on {platform.platform()}\n\n' + '\n'.join(log) + '\n',
            encoding='utf-8')
        return True
    except OSError:
        return False


def main(root=ROOT, say=None):
    root = Path(root)
    if say is None:
        def say(text):
            print(text, flush=True)

    problem = python_problem()
    if problem:
        say(problem)
        return 1
    if not (root / PINNED).is_file() or not (root / SETUP_PINS).is_file():
        say(f'{PINNED} or {SETUP_PINS} is missing from this folder. Download the app again, and unzip all of it.')
        return 1

    only_one = one_set_up_at_a_time(root, say)
    try:
        return set_up(root, say)
    finally:
        if only_one is not None:
            only_one.release()


def set_up(root, say):
    """Make sure ``.venv`` is ready for this version of the app. Returns 0 when it can start, 1 when it cannot."""
    current = root / CURRENT
    try:
        recover(root)
    except OSError:
        pass

    if not ready(current, root) and ready(root / PREVIOUS, root):
        try:
            go_back(root)
            say('This is the version of the app from before the last update, so its set-up from then is back in use.')
        except OSError:
            pass  # then it is set up the usual way below

    if ready(current, root):
        tidy(root)
        return 0

    old_one_starts = current.exists() and runs(python_in(current))
    if old_one_starts and app_is_running():
        say('An update is waiting, but WoW Fish YOLO is still running. Quit it first (press Quit on its page), '
            'then double-click the starter again to finish the update.')
        return 0  # the app then points at the copy that is running

    waiting = ready(root / NEW, root)  # one that was built and checked earlier only has to be put in place
    if waiting:
        say('Finishing the set-up that was ready...')
    elif current.exists():
        say('Updating what WoW Fish YOLO needs. This takes a few minutes. The set-up you have is kept until the new one works.')
    else:
        say('Setting up WoW Fish YOLO. This happens once and takes a few minutes...')

    log = []
    try:
        if not waiting:
            problem = system_problem()
            if problem:
                raise SetupFailed(problem)
            build(root, log, say)
        had_one = current.exists()
        try:
            swap(root)
        except OSError as error:
            log.append(f'{type(error).__name__}: {error}')
            if had_one:
                raise SetupFailed('The new set-up is ready, but the old one is still in use, so it could not be switched over. '
                                  'Close every WoW Fish YOLO window, then double-click the starter again.') from None
            raise SetupFailed(f'The new set-up is ready, but it could not be moved into place ({error.strerror or error}). '
                              'Double-click the starter again.') from None
    except SetupFailed as error:
        say('')
        say(f'Setting up did not finish. {error}')
        version = python_version()
        if version > NEWEST_KNOWN:
            say(f'It used Python {version[0]}.{version[1]}, which may be too new. Python 3.13 is known to work: '
                'install it as well, then double-click the starter again.')
        if _write_log(root, log):
            say(f'The details are in {LOG} in this folder.')
        if old_one_starts and fits(python_in(current), root, strict=False)[0]:
            say('')
            say('Starting with the set-up that worked before. It tries the update again the next time you start.')
            return 0
        if old_one_starts:
            say('The set-up from before does not fit this version of the app, so it cannot start until the update works.')
        return 1

    say('Done.')
    say('')
    return 0


if __name__ == '__main__':
    sys.exit(main())
