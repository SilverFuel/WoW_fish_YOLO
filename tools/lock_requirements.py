"""Make requirements.txt again from requirements.in.

    python tools/lock_requirements.py                  after changing a version in requirements.in
    python tools/lock_requirements.py --as-of MOMENT   choose as if it were that moment, e.g. 2026-11-23T04:30:00Z
    python tools/lock_requirements.py --check          only say whether requirements.txt still matches requirements.in

requirements.in lists what the app uses directly, each at one exact version. requirements.txt is
the whole list: those, plus everything they need in turn, each at one exact version, worked out
once for Windows, macOS and Linux and for every supported Python. The starters install exactly
that list, so two people who set up the same version of the app get the same parts.

Versions that are already in requirements.txt are kept as long as they still fit, so only what
you changed moves. Needs uv (https://docs.astral.sh/uv/): pip can only work a list out for the
one system it runs on.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE, PINNED = ROOT / 'requirements.in', ROOT / 'requirements.txt'
OLDEST_PYTHON = '3.11'
HEADER = """\
# Made from requirements.in by tools/lock_requirements.py. Do not edit by hand.
#
# Every part WoW Fish YOLO needs, and everything those need in turn, each at one exact version:
# for Windows and macOS (and Linux, which only runs the pretend game), Python 3.11 to 3.14.
# The starters install exactly this list.
"""


def compile_to(target, as_of=None):
    uv = shutil.which('uv')
    if uv is None:
        print('This needs uv, and it was not found. See https://docs.astral.sh/uv/')
        return False
    command = [uv, 'pip', 'compile', str(SOURCE.name), '--universal', '--python-version', OLDEST_PYTHON,
               '--no-header', '--quiet', '--output-file', str(target)]
    if as_of:
        command += ['--exclude-newer', as_of]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        print(result.stderr.strip() or result.stdout.strip())
        return False
    target.write_text(HEADER + target.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--as-of', help='only use versions that existed at this moment (an ISO date or date and time)')
    parser.add_argument('--check', action='store_true', help='do not write; say whether requirements.txt is up to date')
    args = parser.parse_args(argv)

    if not args.check:
        if not compile_to(PINNED, args.as_of):
            return 1
        print(f'Wrote {PINNED.name}. Run the tests and tools/check_launcher.py before this goes out.')
        return 0

    with tempfile.TemporaryDirectory() as temporary:
        trial = Path(temporary) / PINNED.name
        shutil.copyfile(PINNED, trial)  # so the versions already chosen are kept where they still fit
        if not compile_to(trial, args.as_of):
            return 1
        if trial.read_text(encoding='utf-8') == PINNED.read_text(encoding='utf-8'):
            print(f'{PINNED.name} matches {SOURCE.name}.')
            return 0
    print(f'{PINNED.name} does not match {SOURCE.name}. Run: python tools/lock_requirements.py')
    return 1


if __name__ == '__main__':
    sys.exit(main())
