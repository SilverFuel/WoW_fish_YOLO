"""Checks that everything WoW Fish YOLO needs is installed and fits together.

    python -m fishbot.selfcheck            what `python bot.py --check` runs
    python -m fishbot.selfcheck --strict   also insists on exactly the pinned versions (used right after setting up)

It looks at: the Python version, each part it needs (is it there, is it new enough for this
version of the app, is it the version that was tested), that the picture and model parts work
together, that the model file is the real thing, and that the parts for this system load.
Nothing is pressed, clicked or captured, and nothing is changed.
"""
from __future__ import annotations

import importlib
import importlib.metadata
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINNED = ROOT / 'requirements.txt'
MODEL = ROOT / 'models' / 'splash.onnx'
SMALLEST_MODEL_BYTES = 10 * 1024 * 1024  # the real file is about 50 MB; a failed download is far smaller

OLDEST_PYTHON, NEWEST_KNOWN_PYTHON = (3, 11), (3, 14)

# The oldest version of each part that this version of the app works with.
NEEDS = {
    'onnxruntime': '1.17', 'numpy': '1.26', 'opencv-python-headless': '4.9', 'mss': '9.0.1', 'pyautogui': '0.9.54',
    'psutil': '5.9', 'pywin32': '306',
    'pyobjc-core': '10.0', 'pyobjc-framework-quartz': '10.0', 'pyobjc-framework-cocoa': '10.0',
    'pyobjc-framework-applicationservices': '10.0',
}
# The parts the app uses itself, and what is imported from each: on every system, on Windows, on a Mac.
EVERYWHERE = {'onnxruntime': ['onnxruntime'], 'numpy': ['numpy'], 'opencv-python-headless': ['cv2'], 'mss': ['mss'],
              'pyautogui': ['pyautogui']}
ON_WINDOWS = {'psutil': ['psutil'], 'pywin32': ['win32api', 'win32con', 'win32gui', 'win32process', 'pywintypes']}
ON_A_MAC = {'pyobjc-core': ['objc'], 'pyobjc-framework-quartz': ['Quartz'], 'pyobjc-framework-cocoa': ['AppKit'],
            'pyobjc-framework-applicationservices': ['ApplicationServices']}

OK, NOTE, PROBLEM = 'ok', 'note', 'problem'


@dataclass(frozen=True)
class Finding:
    level: str  # OK, NOTE (worth knowing, not in the way) or PROBLEM (it will not work like this)
    text: str


def _same_name(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def numbers(version):
    """The leading numbers of a version, for comparing: '2.5.5' -> (2, 5, 5), '312' -> (312,)."""
    found = re.match(r'\d+(?:\.\d+)*', version.strip())
    return tuple(int(part) for part in found.group(0).split('.')) if found else ()


def at_least(version, wanted):
    have, need = numbers(version), numbers(wanted)
    width = max(len(have), len(need))
    return have + (0,) * (width - len(have)) >= need + (0,) * (width - len(need))


def _marker_checker():
    """Something that says whether a line of the pinned list applies to this system, or None if nothing can."""
    for module in ('packaging.markers', 'pip._vendor.packaging.markers'):
        try:
            marker = importlib.import_module(module).Marker
        except Exception:
            continue
        return lambda text: marker(text).evaluate()
    return None


def pinned_here(path=PINNED):
    """The pinned version of every part that belongs on this system: {name: version}, or None if that cannot be told."""
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return None
    applies = _marker_checker()
    if applies is None:
        return None

    pins = {}
    for line in lines:
        line = line.split(' #')[0].strip()
        if not line or line.startswith(('#', '-')):
            continue
        requirement, _, marker = line.partition(';')
        name, separator, version = requirement.strip().partition('==')
        if not separator:
            continue
        try:
            if marker.strip() and not applies(marker.strip()):
                continue
        except Exception:
            return None
        pins[_same_name(name)] = version.strip()
    return pins


def _python(findings, version=None):
    version = sys.version_info[:2] if version is None else version
    shown = f'Python {version[0]}.{version[1]}'
    if version < OLDEST_PYTHON:
        findings.append(Finding(PROBLEM, f'This is {shown}. It needs Python {OLDEST_PYTHON[0]}.{OLDEST_PYTHON[1]} or newer; '
                                         'Python 3.13 is the one to get.'))
    elif sys.maxsize <= 2 ** 32:
        findings.append(Finding(PROBLEM, f'This is a 32-bit {shown}. It needs a 64-bit Python.'))
    elif version > NEWEST_KNOWN_PYTHON:
        findings.append(Finding(NOTE, f'This is {shown}, which is newer than the ones it has been tried with '
                                      f'(up to {NEWEST_KNOWN_PYTHON[0]}.{NEWEST_KNOWN_PYTHON[1]}).'))
    else:
        findings.append(Finding(OK, f'{shown} is one it works with.'))


def _parts(findings, strict, pins, system):
    wanted = dict(EVERYWHERE)
    if system == 'win32':
        wanted.update(ON_WINDOWS)
    elif system == 'darwin':
        wanted.update(ON_A_MAC)

    for name, modules in wanted.items():
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            findings.append(Finding(PROBLEM, f'{name} is not installed.'))
            continue

        # On Linux, which only runs the pretend game, the part that presses keys needs a desktop just to load.
        loadable = modules if not (name == 'pyautogui' and system not in ('win32', 'darwin')) else []
        broken = ''
        for module in loadable:
            try:
                importlib.import_module(module)
            except Exception as error:  # a broken install can fail in many ways, not only with ImportError
                broken = f'{name} {version} is installed but does not load ({module}: {type(error).__name__}: {error}).'
                break
        if broken:
            findings.append(Finding(PROBLEM, broken))
            continue

        if not at_least(version, NEEDS[name]):
            findings.append(Finding(PROBLEM, f'{name} {version} is too old for this version of the app, '
                                             f'which needs {NEEDS[name]} or newer.'))
        elif pins is not None and name in pins and pins[name] != version:
            findings.append(Finding(PROBLEM if strict else NOTE,
                                    f'{name} is {version}; this version of the app was tested with {pins[name]}.'))
        else:
            findings.append(Finding(OK, f'{name} {version}'))

    if pins is None:
        findings.append(Finding(PROBLEM if strict else NOTE,
                                'The list of tested versions (requirements.txt) could not be read, so the versions '
                                'were only checked for being new enough.'))


def _pictures_and_model(findings):
    """The parts that handle pictures have to fit each other, and the model has to be the real file."""
    try:
        import cv2
        import numpy

        small = cv2.resize(numpy.zeros((36, 64, 3), dtype=numpy.uint8), (32, 18), interpolation=cv2.INTER_AREA)
        if small.shape != (18, 32, 3):
            raise RuntimeError(f'a resized picture came out as {small.shape}')
    except Exception as error:
        findings.append(Finding(PROBLEM, f'numpy and opencv do not work together ({type(error).__name__}: {error}).'))
        return

    try:
        import onnxruntime

        offered = onnxruntime.get_available_providers()
    except Exception as error:
        findings.append(Finding(PROBLEM, f'onnxruntime does not load ({type(error).__name__}: {error}).'))
        return
    if 'CPUExecutionProvider' not in offered:
        findings.append(Finding(PROBLEM, 'onnxruntime cannot run on the processor here '
                                         f'(it offers: {", ".join(offered) or "nothing"}).'))
        return

    try:
        size = MODEL.stat().st_size
    except OSError:
        findings.append(Finding(PROBLEM, f'The model file is missing: {MODEL}. Download the app again.'))
        return
    if size < SMALLEST_MODEL_BYTES:
        findings.append(Finding(PROBLEM, f'The model file is only {size} bytes, so it did not download whole: {MODEL}. '
                                         'Download the app again.'))
        return

    try:
        session = onnxruntime.InferenceSession(str(MODEL), providers=['CPUExecutionProvider'])
        feed = session.get_inputs()[0]
        answer = session.run(None, {feed.name: numpy.zeros((1, 3, 320, 320), dtype=numpy.float32)})[0]
        if answer.ndim != 3 or answer.shape[:2] != (1, 5):
            raise RuntimeError(f'it answered with shape {answer.shape}, not 1 x 5 x N')
    except Exception as error:
        findings.append(Finding(PROBLEM, f'The model file could not be used ({type(error).__name__}: {error}). '
                                         'Download the app again.'))
        return
    findings.append(Finding(OK, f'The model file loads and answers ({size // (1024 * 1024)} MB).'))


def _this_system(findings, system):
    if system not in ('win32', 'darwin'):
        findings.append(Finding(NOTE, 'It runs on Windows and macOS. On this system only the pretend game works: '
                                      'python bot.py --demo'))
        return
    try:
        from fishbot import platforms

        label = platforms.load().LABEL
    except Exception as error:
        findings.append(Finding(PROBLEM, f'The parts for this system do not load ({type(error).__name__}: {error}).'))
        return
    findings.append(Finding(OK, f'The parts for {label} load.'))


def run(strict=False):
    """Every check, as a list of findings. Never raises: a check that cannot run is itself a finding."""
    findings = []
    system = sys.platform
    _python(findings)
    _parts(findings, strict, pinned_here(), system)
    if not any(finding.level == PROBLEM for finding in findings):
        # These need the parts above, and would only repeat the same problems.
        _pictures_and_model(findings)
        _this_system(findings, system)
    return findings


def passed(findings):
    return not any(finding.level == PROBLEM for finding in findings)


def report(findings):
    """The findings as lines for a person, problems marked so they stand out."""
    marks = {OK: 'OK      ', NOTE: 'NOTE    ', PROBLEM: 'PROBLEM '}
    lines = [f'{marks[finding.level]}{finding.text}' for finding in findings]
    lines.append('')
    lines.append('Everything it needs is in place.' if passed(findings)
                 else 'Something is not right. What to do about it: "Starting afresh" in docs/install.md')
    return lines


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    findings = run(strict='--strict' in arguments)
    print('\n'.join(report(findings)), flush=True)
    return 0 if passed(findings) else 1


if __name__ == '__main__':
    sys.exit(main())
