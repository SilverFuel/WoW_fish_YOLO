"""What the program says about its own use of the computer. It must answer or say "unknown", never fail."""
import subprocess
import sys
import threading
import time

import pytest

from fishbot import resources
from tests.conftest import ROOT


def test_memory_is_a_plausible_number_and_follows_what_is_held():
    # Asked in a program of its own: in this one, memory that earlier tests let go of at the same
    # moment would blur the answer.
    script = ('from fishbot import resources\n'
              'before = resources.memory_bytes()\n'
              'held = bytearray(80 * resources.MEBIBYTE)\n'
              "held[::4096] = b'x' * len(held[::4096])\n"  # touch every page, so that it is really there
              'print(before, resources.memory_bytes())\n')
    answer = subprocess.run([sys.executable, '-c', script], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert answer.returncode == 0, answer.stderr
    before, holding = answer.stdout.split()
    if before == 'None':
        pytest.skip('this system will not say how much memory is in use')

    assert 5 * resources.MEBIBYTE < int(before) < 64 * 1024 * resources.MEBIBYTE
    assert int(holding) - int(before) > 60 * resources.MEBIBYTE


def test_the_peak_is_never_below_what_is_in_use_now():
    now, peak = resources.memory_bytes(), resources.peak_memory_bytes()
    if now is None or peak is None:
        pytest.skip('this system will not say')
    assert peak >= now * 0.9  # read a moment apart, so not to the byte


def test_processor_time_goes_up_with_work_and_hardly_with_waiting():
    started = resources.cpu_seconds()
    time.sleep(0.2)
    waited = resources.cpu_seconds() - started
    # Work until it shows, however long that takes by the clock: on a machine shared with other programs,
    # 0.2 seconds of trying came to less than 0.1 seconds of processor time, and that is not a fault here.
    deadline = time.perf_counter() + 30
    while resources.cpu_seconds() - started - waited <= 0.1 and time.perf_counter() < deadline:
        sum(range(1000))
    worked = resources.cpu_seconds() - started - waited

    assert waited < 0.15
    assert worked > 0.1


def test_new_threads_are_counted_while_they_run():
    before = resources.thread_count()
    release = threading.Event()
    threads = [threading.Thread(target=release.wait, daemon=True) for _ in range(6)]
    for thread in threads:
        thread.start()
    try:
        # Not to the thread: another test's helper may be ending at the same moment.
        assert resources.thread_count() >= before + 4
    finally:
        release.set()
        for thread in threads:
            thread.join()
    assert resources.thread_count() <= before + 1


def test_there_is_always_at_least_one_core():
    assert resources.cpu_cores() >= 1


def test_a_snapshot_has_every_number():
    assert set(resources.snapshot()) == {'memory_bytes', 'peak_memory_bytes', 'cpu_seconds', 'threads', 'cpu_cores'}


def test_bytes_are_said_in_megabytes_and_unknown_is_said_as_unknown():
    assert resources.megabytes(300 * resources.MEBIBYTE) == '300 MB'
    assert resources.megabytes(None) == 'unknown'


def test_on_a_system_without_its_own_counters_the_systems_tool_is_asked(monkeypatch):
    monkeypatch.setattr(resources, '_with_psutil', lambda: None)
    monkeypatch.setattr(sys, 'platform', 'freebsd14')  # not Linux, Windows or macOS, which are asked directly
    asked = []

    def ps(command, **options):
        asked.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='  20480\n', stderr='')

    monkeypatch.setattr(subprocess, 'run', ps)

    assert resources.memory_bytes() == 20480 * 1024
    assert asked[0][:3] == ['ps', '-o', 'rss=']


def test_nothing_fails_when_the_system_will_not_answer(monkeypatch):
    def broken(*arguments, **options):
        raise OSError('not allowed')

    monkeypatch.setattr(resources, '_with_psutil', lambda: None)
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(resources, '_mac_task', broken)   # macOS will not say, and neither will its tool
    monkeypatch.setattr(subprocess, 'run', broken)
    monkeypatch.setattr(time, 'process_time', broken)
    monkeypatch.setattr(threading, 'active_count', broken)

    assert resources.memory_bytes() is None
    assert resources.cpu_seconds() is None
    assert resources.thread_count() is None
    assert resources.megabytes(resources.memory_bytes()) == 'unknown'


def test_on_a_mac_the_system_is_asked_directly_and_no_other_program_is_started(monkeypatch):
    # Starting "ps" for every reading took long enough on a Mac to make the speed check miss looks.
    def another_program(*arguments, **options):
        raise AssertionError('another program was started')

    monkeypatch.setattr(resources, '_with_psutil', lambda: None)
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(resources, '_mac_task', lambda: (123456789, 9))
    monkeypatch.setattr(subprocess, 'run', another_program)

    assert resources.memory_bytes() == 123456789
    assert resources.thread_count() == 9


def test_what_macos_fills_in_has_the_size_macos_expects():
    import ctypes

    layout = resources._mac_task_layout()

    assert ctypes.sizeof(layout) == 96   # struct proc_taskinfo: six 64-bit numbers, then twelve 32-bit ones
    assert layout.resident_size.offset == 8 and layout.threads.offset == 48 + 9 * 4


@pytest.mark.skipif(sys.platform != 'darwin', reason='needs macOS')
def test_on_a_real_mac_the_numbers_come_from_the_system_itself(monkeypatch):
    def another_program(*arguments, **options):
        raise AssertionError('another program was started')

    monkeypatch.setattr(resources, '_with_psutil', lambda: None)
    monkeypatch.setattr(subprocess, 'run', another_program)

    memory, threads = resources._mac_task()
    assert 5 * resources.MEBIBYTE < memory < 16 * 1024 * resources.MEBIBYTE
    assert threads >= threading.active_count() >= 1
    assert resources.memory_bytes() is not None and abs(resources.memory_bytes() - memory) < 64 * resources.MEBIBYTE
    assert resources.thread_count() == resources._mac_task()[1]


def test_psutil_is_used_when_it_is_there(monkeypatch):
    class Process:
        def memory_info(self):
            return type('Info', (), {'rss': 123456789, 'peak_wset': 223456789})()

        def num_threads(self):
            return 17

    monkeypatch.setattr(resources, '_with_psutil', Process)

    assert resources.memory_bytes() == 123456789
    assert resources.thread_count() == 17
