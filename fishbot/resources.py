"""How much of the computer this program is using right now: memory, processor time and threads.

Only the standard library is needed. psutil is used when it happens to be installed (it is on
Windows), because it gives the same answer on every system. Nothing here ever raises: a number
that cannot be read comes back as None, and the caller says "unknown" rather than guess.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

MEBIBYTE = 1024 * 1024


def _with_psutil():
    try:
        import psutil
        return psutil.Process()
    except Exception:  # not installed, or not usable here
        return None


def _windows_memory():
    """(in use now, highest so far) in bytes, asked of Windows directly."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                    ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                    ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                    ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    read = kernel32.K32GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    if not read(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None, None
    return int(counters.WorkingSetSize), int(counters.PeakWorkingSetSize)


def memory_bytes():
    """The memory this program holds right now, in bytes, or None if the system will not say."""
    try:
        process = _with_psutil()
        if process is not None:
            return int(process.memory_info().rss)
        if sys.platform.startswith('linux'):
            with open('/proc/self/statm', encoding='ascii') as status:
                return int(status.read().split()[1]) * os.sysconf('SC_PAGE_SIZE')
        if sys.platform == 'win32':
            return _windows_memory()[0]
        # macOS and the rest: the standard library only knows the peak, so ask the system's own tool.
        answer = subprocess.run(['ps', '-o', 'rss=', '-p', str(os.getpid())], capture_output=True, text=True, timeout=5)
        return int(answer.stdout.strip()) * 1024
    except Exception:
        return None


def peak_memory_bytes():
    """The most memory this program has held since it started, in bytes, or None if unknown."""
    try:
        if sys.platform == 'win32':
            process = _with_psutil()
            if process is not None:
                return int(process.memory_info().peak_wset)
            return _windows_memory()[1]
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak) if sys.platform == 'darwin' else int(peak) * 1024  # macOS counts bytes, Linux kilobytes
    except Exception:
        return None


def cpu_seconds():
    """Processor time this program has used so far, over all of its threads, in seconds."""
    try:
        return time.process_time()
    except Exception:
        return None


def thread_count():
    """How many threads this program runs. With psutil that includes the ones other libraries
    started for themselves; without it, only the ones Python knows about."""
    try:
        process = _with_psutil()
        if process is not None:
            return int(process.num_threads())
        if sys.platform.startswith('linux'):
            return len(os.listdir('/proc/self/task'))
    except Exception:
        pass
    try:
        return threading.active_count()
    except Exception:
        return None


def cpu_cores():
    """How many processor cores this program may use; at least 1."""
    try:
        if hasattr(os, 'sched_getaffinity'):
            return max(1, len(os.sched_getaffinity(0)))
        return max(1, os.cpu_count() or 1)
    except Exception:
        return 1


def snapshot():
    """All of the above at one moment, as plain numbers (None where unknown)."""
    return {'memory_bytes': memory_bytes(), 'peak_memory_bytes': peak_memory_bytes(),
            'cpu_seconds': cpu_seconds(), 'threads': thread_count(), 'cpu_cores': cpu_cores()}


def megabytes(count):
    """Bytes as text for people: '312 MB', or 'unknown'."""
    return 'unknown' if count is None else f'{round(count / MEBIBYTE)} MB'
