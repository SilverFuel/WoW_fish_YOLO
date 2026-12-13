"""One running copy at a time.

Two copies would both press keys and click, so a copy claims a lock when it starts and holds it
until it ends. The lock is a file that the operating system keeps locked for the life of the
process: when the process ends, however it ends, the system lets go of it, so a crash never
leaves a lock behind. Beside the lock, the running copy writes down the address of its page, so
a second start can open that page instead.
"""
from __future__ import annotations

import errno
import sys
import time
from pathlib import Path

REAL = 'running'  # the one copy that may press keys, whatever settings file or port it uses
NO_PAGE = 'no page'  # what a copy in the text window writes down where the address of a page would be


def demo_name(port):
    """The pretend game presses nothing, so it only needs to be the one copy on its port."""
    return f'demo-{port}'


def _lock(handle):
    """Ask the system for the file, without waiting. Raises OSError if another process has it."""
    if sys.platform == 'win32':
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle):
    if sys.platform == 'win32':
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _taken(error):
    """Whether a failed lock means "another process has it", rather than "locks do not work here"."""
    return error.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)


class Claim:
    """This process is the running copy. Keep it until the app ends, then ``release`` it."""

    def __init__(self, handle, address_file, problem=''):
        self._handle = handle
        self._address_file = address_file
        # Why it could not be made sure that this is the only copy, if it could not: '' when it could.
        self.problem = problem

    def say_where(self, address):
        """Write down the address of this copy's page for a second start to find, or NO_PAGE if it has none."""
        try:
            self._address_file.write_text(address, encoding='utf-8')
        except OSError:
            pass  # a second start then says it is running without being able to open the page

    def release(self):
        if self._handle is None:
            return
        try:
            self._address_file.unlink()
        except OSError:
            pass
        try:
            _unlock(self._handle)
        except OSError:
            pass
        self._handle.close()
        self._handle = None


def claim(folder, name):
    """Become the running copy. Returns a Claim, or None when another copy already is.

    If the lock cannot be used at all (the folder cannot be written, or the disk does not do
    locks), the app still starts: a broken lock must not keep anyone from fishing. The Claim then
    carries the reason in ``problem``.
    """
    folder = Path(folder)
    address_file = folder / f'{name}.address'
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handle = open(folder / f'{name}.lock', 'a+b')
    except OSError as error:
        return Claim(None, address_file, problem=error.strerror or str(error))

    try:
        _lock(handle)
    except Exception as error:
        handle.close()
        if isinstance(error, OSError) and _taken(error):
            return None
        # Locking is not available here at all (some network drives, for one).
        return Claim(None, address_file, problem=f'{type(error).__name__}: {error}')

    try:
        address_file.unlink()  # an address left by a copy that was cut off is not this copy's
    except OSError:
        pass
    return Claim(handle, address_file)


def is_running(folder, name):
    """Whether a copy holds this lock right now."""
    lock = Path(folder) / f'{name}.lock'
    if not lock.exists():
        return False
    try:
        handle = open(lock, 'a+b')
    except OSError:
        return False
    try:
        _lock(handle)
    except Exception as error:
        return isinstance(error, OSError) and _taken(error)
    else:
        try:
            _unlock(handle)
        except OSError:
            pass
        return False
    finally:
        handle.close()


def any_running(folder):
    """Whether any copy, real or pretend, holds a lock in this folder."""
    try:
        names = [path.stem for path in Path(folder).glob('*.lock')]
    except OSError:
        return False
    return any(is_running(folder, name) for name in names)


def where(folder, name, wait_seconds=0.0):
    """The page address the running copy wrote down, NO_PAGE if it said it has none, or '' if it said nothing (yet).

    A copy that has only just started has not opened its page yet, so this can wait a little.
    """
    address_file = Path(folder) / f'{name}.address'
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            address = address_file.read_text(encoding='utf-8').strip()
        except OSError:
            address = ''
        if address or time.monotonic() >= deadline:
            return address
        time.sleep(0.25)
