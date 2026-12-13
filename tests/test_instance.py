"""One running copy at a time: the lock a copy holds while it runs, and the address it leaves for a second start."""
import errno
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fishbot import instance

ROOT = Path(__file__).resolve().parent.parent

# A second process that becomes the running copy, says so, and then waits to be ended.
HOLD = """
import sys, time
sys.path.insert(0, sys.argv[1])
from fishbot import instance
claim = instance.claim(sys.argv[2], sys.argv[3])
print('taken' if claim is None else 'mine', flush=True)
if claim is not None:
    claim.say_where('http://127.0.0.1:1/')
    time.sleep(120)
"""


def other_process(folder, name='running'):
    process = subprocess.Popen([sys.executable, '-c', HOLD, str(ROOT), str(folder), name],
                               stdout=subprocess.PIPE, text=True)
    return process, process.stdout.readline().strip()


def end(process):
    process.kill()
    process.wait(timeout=30)
    process.stdout.close()


def test_the_first_copy_gets_the_lock_and_the_second_does_not(tmp_path):
    first = instance.claim(tmp_path, 'running')
    try:
        assert first is not None and first.problem == ''
        assert instance.claim(tmp_path, 'running') is None
        assert instance.is_running(tmp_path, 'running')
    finally:
        first.release()


def test_the_lock_is_free_again_once_the_copy_has_ended(tmp_path):
    instance.claim(tmp_path, 'running').release()

    assert not instance.is_running(tmp_path, 'running')
    again = instance.claim(tmp_path, 'running')
    assert again is not None
    again.release()
    again.release()  # letting go twice is harmless


def test_a_copy_in_another_process_holds_it_too(tmp_path):
    process, said = other_process(tmp_path)
    try:
        assert said == 'mine'
        assert instance.claim(tmp_path, 'running') is None
        assert instance.is_running(tmp_path, 'running')
        assert instance.any_running(tmp_path)
        assert instance.where(tmp_path, 'running', wait_seconds=10) == 'http://127.0.0.1:1/'

        second, said_second = other_process(tmp_path)
        end(second)
        assert said_second == 'taken'
    finally:
        end(process)


def test_a_copy_that_was_cut_off_leaves_no_lock_behind(tmp_path):
    process, said = other_process(tmp_path)
    assert said == 'mine'
    assert instance.where(tmp_path, 'running', wait_seconds=10)
    end(process)  # killed outright: it had no chance to tidy up

    assert not instance.is_running(tmp_path, 'running')
    claim = instance.claim(tmp_path, 'running')
    try:
        assert claim is not None and claim.problem == ''
        # The address the dead copy wrote down is not this copy's.
        assert instance.where(tmp_path, 'running') == ''
    finally:
        claim.release()


def test_the_running_copy_leaves_its_address_and_takes_it_away_again(tmp_path):
    claim = instance.claim(tmp_path, 'running')
    assert instance.where(tmp_path, 'running') == ''

    claim.say_where('http://127.0.0.1:8765/')
    assert instance.where(tmp_path, 'running') == 'http://127.0.0.1:8765/'

    claim.release()
    assert instance.where(tmp_path, 'running') == ''


def test_asking_where_waits_a_moment_for_a_copy_that_has_only_just_started(tmp_path):
    started = time.monotonic()
    assert instance.where(tmp_path, 'running', wait_seconds=0.6) == ''
    assert time.monotonic() - started >= 0.5


def test_locks_with_different_names_do_not_get_in_each_others_way(tmp_path):
    real = instance.claim(tmp_path, instance.REAL)
    pretend = instance.claim(tmp_path, instance.demo_name(8765))
    try:
        assert real is not None and pretend is not None
        assert instance.demo_name(8765) != instance.demo_name(8766)
        assert instance.any_running(tmp_path)
    finally:
        real.release()
        pretend.release()
    assert not instance.any_running(tmp_path)


def test_nothing_is_running_where_nothing_ever_ran(tmp_path):
    assert not instance.is_running(tmp_path, 'running')
    assert not instance.any_running(tmp_path)
    assert not instance.any_running(tmp_path / 'never made')
    assert instance.where(tmp_path, 'running') == ''


def test_the_folder_is_made_when_it_is_not_there_yet(tmp_path):
    claim = instance.claim(tmp_path / 'profile' / 'WoWFishYOLO', 'running')
    try:
        assert claim is not None and claim.problem == ''
    finally:
        claim.release()


def test_a_folder_that_cannot_be_written_does_not_keep_the_app_from_starting(tmp_path):
    in_the_way = tmp_path / 'a file, not a folder'
    in_the_way.write_text('x')

    claim = instance.claim(in_the_way / 'WoWFishYOLO', 'running')

    assert claim is not None and claim.problem
    claim.say_where('http://127.0.0.1:8765/')  # neither of these may raise
    claim.release()


def test_a_disk_that_does_not_do_locks_does_not_keep_the_app_from_starting(tmp_path, monkeypatch):
    def no_locks_here(handle):
        raise OSError(errno.ENOLCK, 'No locks available')

    monkeypatch.setattr(instance, '_lock', no_locks_here)

    claim = instance.claim(tmp_path, 'running')

    assert claim is not None and 'No locks available' in claim.problem
    assert not instance.is_running(tmp_path, 'running')
    claim.release()


@pytest.mark.parametrize('number', [errno.EACCES, errno.EAGAIN])
def test_only_a_lock_that_is_held_counts_as_another_copy(tmp_path, monkeypatch, number):
    def held(handle):
        raise OSError(number, 'held by another process')

    monkeypatch.setattr(instance, '_lock', held)

    assert instance.claim(tmp_path, 'running') is None
    (tmp_path / 'running.lock').touch()
    assert instance.is_running(tmp_path, 'running')
