"""Setting up and updating what the app needs, without ever losing a set-up that works.

Nothing here downloads anything: Python's own environment maker, pip and the app's check are
stood in for. tools/check_launcher.py does the real thing, through the starter.
"""
import os
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from fishbot import install, instance

LIST_A = 'mss==10.2.0\n'
LIST_B = 'mss==10.3.0\n'


class Pretend:
    """Stands in for making an environment, for pip, and for the app's own check."""

    def __init__(self, monkeypatch):
        self.built = 0
        self.pip_prints = ''       # what pip would print when it fails; '' means it works
        self.new_one_passes = True
        self.old_one_fits = True
        self.app_running = False
        monkeypatch.setattr(install, 'make_environment', self.make_environment)
        monkeypatch.setattr(install, 'install_into', self.install_into)
        monkeypatch.setattr(install, 'fits', self.fits)
        monkeypatch.setattr(install, 'runs', self.runs)
        monkeypatch.setattr(install, 'app_is_running', lambda: self.app_running)

    def make_environment(self, folder, root, log):
        self.built += 1
        python = install.python_in(folder)
        python.parent.mkdir(parents=True)
        python.write_text('python')
        (Path(folder) / 'build').write_text(str(self.built))

    def install_into(self, python, root, log):
        if self.pip_prints:
            log.append(self.pip_prints)
            raise install.SetupFailed(install.explain(self.pip_prints))

    def fits(self, python, root, strict):
        passes = self.new_one_passes if strict else self.old_one_fits
        return passes, 'OK      mss 10.2.0' if passes else 'PROBLEM mss is not installed.'

    def runs(self, python):
        try:
            return Path(python).read_text() == 'python'
        except OSError:
            return False


@pytest.fixture
def pretend(monkeypatch):
    return Pretend(monkeypatch)


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / 'the app folder'
    folder.mkdir()
    (folder / install.PINNED).write_text(LIST_A)
    (folder / install.SETUP_PINS).write_text('pip==26.3\n')
    return folder


def set_up(root):
    said = []
    code = install.main(root, say=said.append)
    return code, '\n'.join(said)


def build_number(root, name=install.CURRENT):
    try:
        return int((root / name / 'build').read_text())
    except OSError:
        return None


def folders(root):
    return sorted(path.name for path in root.iterdir() if path.name.startswith('.venv') and path.is_dir())


def a_new_version_arrives(root):
    (root / install.PINNED).write_text(LIST_B)


def the_app_has_started(root):
    (root / install.CURRENT / install.STARTED).touch()


# ----- the first time -----

def test_the_first_start_sets_everything_up(root, pretend):
    code, said = set_up(root)

    assert code == 0
    assert 'This happens once' in said and '1 of 3' in said and '3 of 3' in said and 'Done.' in said
    assert folders(root) == ['.venv']
    assert (root / '.venv' / install.STAMP).read_text() == LIST_A
    assert not (root / install.LOG).exists()


def test_the_next_start_has_nothing_to_do(root, pretend):
    set_up(root)

    code, said = set_up(root)

    assert (code, said) == (0, '')
    assert pretend.built == 1


def test_a_first_set_up_that_fails_says_why_and_leaves_nothing_half_done_in_place(root, pretend):
    pretend.pip_prints = "WARNING: Retrying (Retry(total=4)) after connection broken by 'NewConnectionError'"

    code, said = set_up(root)

    assert code == 1
    assert 'Setting up did not finish.' in said and 'Check your internet connection' in said
    assert 'setup-log.txt' in said and 'NewConnectionError' in (root / install.LOG).read_text()
    assert not (root / '.venv').exists()
    assert 'worked before' not in said


def test_a_set_up_that_does_not_pass_its_own_check_is_not_put_in_place(root, pretend):
    pretend.new_one_passes = False

    code, said = set_up(root)

    assert code == 1
    assert 'did not pass its own check' in said and 'PROBLEM mss is not installed.' in said
    assert not (root / '.venv').exists()


def test_what_went_wrong_last_time_is_tried_again_from_the_start(root, pretend):
    pretend.pip_prints = 'ERROR: Connection reset by peer'
    set_up(root)
    pretend.pip_prints = ''

    code, said = set_up(root)

    assert code == 0 and folders(root) == ['.venv']
    assert build_number(root) == 2


# ----- updating -----

def test_an_update_keeps_the_old_set_up_until_the_app_has_started_with_the_new_one(root, pretend):
    set_up(root)
    the_app_has_started(root)
    a_new_version_arrives(root)

    code, said = set_up(root)

    assert code == 0 and 'kept until the new one works' in said
    assert folders(root) == ['.venv', '.venv-previous']
    assert build_number(root) == 2 and build_number(root, '.venv-previous') == 1
    assert (root / '.venv' / install.STAMP).read_text() == LIST_B

    set_up(root)  # started again, but the app itself never came up
    assert folders(root) == ['.venv', '.venv-previous']

    the_app_has_started(root)
    assert set_up(root) == (0, '')
    assert folders(root) == ['.venv']
    assert build_number(root) == 2


def test_an_update_that_fails_leaves_the_set_up_that_works_alone_and_starts_with_it(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.pip_prints = 'ERROR: No matching distribution found for mss==10.3.0'

    code, said = set_up(root)

    assert code == 0
    assert 'Setting up did not finish.' in said and 'mss==10.3.0' in said
    assert 'Starting with the set-up that worked before' in said and 'tries the update again' in said
    assert build_number(root) == 1
    assert (root / '.venv' / install.STAMP).read_text() == LIST_A
    assert 'No matching distribution' in (root / install.LOG).read_text()


def test_the_update_is_tried_again_on_the_next_start(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.pip_prints = 'ERROR: Connection reset by peer'
    set_up(root)
    pretend.pip_prints = ''

    code, said = set_up(root)

    assert code == 0 and 'Done.' in said
    assert (root / '.venv' / install.STAMP).read_text() == LIST_B
    assert build_number(root, '.venv-previous') == 1


def test_an_old_set_up_that_no_longer_fits_the_app_is_not_started_with(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.pip_prints = 'ERROR: Connection reset by peer'
    pretend.old_one_fits = False

    code, said = set_up(root)

    assert code == 1
    assert 'does not fit this version of the app' in said and 'Starting with' not in said
    assert build_number(root) == 1  # still there, untouched


def test_an_update_whose_check_fails_never_replaces_the_set_up_that_works(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.new_one_passes = False

    code, said = set_up(root)

    assert code == 0 and 'did not pass its own check' in said
    assert build_number(root) == 1
    assert not (root / '.venv-previous').exists()


def test_no_update_while_the_app_is_running_from_the_set_up_in_place(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.app_running = True

    code, said = set_up(root)

    assert code == 0 and 'still running' in said and 'Quit it first' in said
    assert pretend.built == 1 and folders(root) == ['.venv']


def test_a_set_up_whose_python_was_removed_is_built_again(root, pretend):
    set_up(root)
    install.python_in(root / '.venv').write_text('this Python is gone')

    code, said = set_up(root)

    assert code == 0 and build_number(root) == 2


def test_the_app_can_ask_for_a_fresh_set_up_by_taking_the_mark_away(root, pretend):
    set_up(root)
    (root / '.venv' / install.STAMP).unlink()  # what bot.py does when a part turns out to be missing or broken

    code, said = set_up(root)

    assert code == 0 and build_number(root) == 2
    assert build_number(root, '.venv-previous') == 1


# ----- going back -----

def test_putting_the_app_back_to_the_version_before_puts_its_set_up_back_too(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    set_up(root)
    (root / install.PINNED).write_text(LIST_A)  # the version from before, put back

    code, said = set_up(root)

    assert code == 0 and 'from before the last update' in said
    assert pretend.built == 2  # nothing was built or downloaded for it
    assert build_number(root) == 1 and folders(root) == ['.venv']


# ----- a set-up that was cut off -----

def test_a_half_built_set_up_is_thrown_away_and_built_again(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    half = root / '.venv-new'
    install.python_in(half).parent.mkdir(parents=True)
    install.python_in(half).write_text('python')
    (half / 'left over').write_text('from the run that was cut off')

    code, said = set_up(root)

    assert code == 0
    assert build_number(root) == 2 and not (root / '.venv' / 'left over').exists()
    assert build_number(root, '.venv-previous') == 1


def test_cut_off_with_the_old_one_moved_aside_and_nothing_in_its_place(root, pretend):
    set_up(root)
    os.rename(root / '.venv', root / '.venv-previous')

    code, said = set_up(root)

    assert (code, said) == (0, '')
    assert build_number(root) == 1 and pretend.built == 1


def test_cut_off_just_before_the_checked_new_one_was_put_in_place(root, pretend):
    set_up(root)
    a_new_version_arrives(root)
    pretend.make_environment(root / '.venv-new', root, [])
    (root / '.venv-new' / install.STAMP).write_text(LIST_B)
    os.rename(root / '.venv', root / '.venv-previous')

    code, said = set_up(root)

    assert code == 0 and 'Finishing the set-up that was ready' in said
    assert pretend.built == 2  # the one that was waiting, not another
    assert build_number(root) == 2 and build_number(root, '.venv-previous') == 1


def test_a_new_one_that_cannot_be_switched_in_leaves_the_old_one_in_place(root, pretend, monkeypatch):
    set_up(root)
    a_new_version_arrives(root)
    really_move = install.move

    def in_use(source, target):
        if Path(source).name == '.venv-new':
            raise PermissionError(13, 'The process cannot access the file because it is being used')
        really_move(source, target)

    monkeypatch.setattr(install, 'move', in_use)
    code, said = set_up(root)

    assert code == 0
    assert 'could not be switched over' in said and 'Starting with the set-up that worked before' in said
    assert build_number(root) == 1 and build_number(root, '.venv-new') == 2

    monkeypatch.setattr(install, 'move', really_move)
    code, said = set_up(root)

    assert code == 0 and 'Finishing the set-up that was ready' in said
    assert pretend.built == 2
    assert build_number(root) == 2 and build_number(root, '.venv-previous') == 1


def test_a_first_set_up_that_cannot_be_moved_into_place_is_finished_at_the_next_start(root, pretend, monkeypatch):
    really_move = install.move

    def held(source, target):
        raise PermissionError(13, 'Access is denied')

    monkeypatch.setattr(install, 'move', held)
    code, said = set_up(root)

    assert code == 1 and 'could not be moved into place' in said and 'Access is denied' in said
    assert folders(root) == ['.venv-new']

    monkeypatch.setattr(install, 'move', really_move)
    code, said = set_up(root)

    assert code == 0 and 'Finishing the set-up that was ready' in said
    assert pretend.built == 1 and folders(root) == ['.venv']


def test_two_starters_do_not_set_up_in_the_same_folder_at_once(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'WAIT_FOR_OTHER_SET_UP_SEC', 0.05)
    other_starter = instance.claim(root, install.SETTING_UP)
    said, result = [], []
    waiting = threading.Event()

    def say(text):
        said.append(text)
        if 'Another window' in text:
            waiting.set()

    second = threading.Thread(target=lambda: result.append(install.main(root, say=say)))
    second.start()
    try:
        assert waiting.wait(10), said
        assert pretend.built == 0  # it has not touched anything while the other one works
    finally:
        other_starter.release()
    second.join(10)

    assert result == [0] and folders(root) == ['.venv']


# ----- which Python, which system -----

def test_a_python_that_is_too_old_is_turned_down_before_anything_is_made(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'python_version', lambda: (3, 10))

    code, said = set_up(root)

    assert code == 1 and 'needs Python 3.11 or newer, and this is Python 3.10' in said and 'python.org' in said
    assert pretend.built == 0


def test_a_32_bit_python_is_turned_down(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'is_64_bit', lambda: False)

    code, said = set_up(root)

    assert code == 1 and '32-bit' in said and '64-bit' in said
    assert pretend.built == 0


def test_an_intel_mac_is_told_which_pythons_its_parts_are_made_for(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'is_intel_mac', lambda: True)
    monkeypatch.setattr(install, 'python_version', lambda: (3, 14))
    assert 'Intel chip' in install.python_problem() and '3.11, 3.12 or 3.13' in install.python_problem()

    monkeypatch.setattr(install, 'python_version', lambda: (3, 13))
    assert install.python_problem() == ''


@pytest.mark.parametrize('version', [(3, 11), (3, 12), (3, 13), (3, 14), (3, 15)])
def test_these_pythons_are_let_through(monkeypatch, version):
    monkeypatch.setattr(install, 'python_version', lambda: version)
    monkeypatch.setattr(install, 'is_intel_mac', lambda: False)

    assert install.python_problem() == ''


def test_a_python_newer_than_the_tested_ones_is_tried_and_named_when_it_fails(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'python_version', lambda: (3, 15))
    pretend.pip_prints = 'ERROR: No matching distribution found for onnxruntime==1.32.0'

    code, said = set_up(root)

    assert code == 1
    assert 'It used Python 3.15, which may be too new' in said and 'Python 3.13 is known to work' in said


def test_a_tested_python_gets_no_such_hint(root, pretend, monkeypatch):
    monkeypatch.setattr(install, 'python_version', lambda: (3, 13))
    pretend.pip_prints = 'ERROR: Connection reset by peer'

    assert 'too new' not in set_up(root)[1]


@pytest.mark.parametrize('macos, problem', [
    ('10.15.7', True), ('13.6.9', True), ('14.7', True), ('15.0', False), ('15.6.1', False), ('26.1', False),
    ('', False), ('odd', False), ('10.16', False),
])
def test_a_mac_too_old_for_the_pinned_parts_is_told_so(monkeypatch, macos, problem):
    monkeypatch.setattr(install, 'macos_version', lambda: macos)

    said = install.system_problem()

    assert bool(said) is problem
    if problem:
        assert f'macOS {install.OLDEST_MACOS} or newer' in said and macos in said


def test_on_a_mac_that_is_too_old_nothing_is_downloaded_and_an_old_set_up_keeps_working(root, pretend, monkeypatch):
    set_up(root)
    a_new_version_arrives(root)
    monkeypatch.setattr(install, 'macos_version', lambda: '14.7')

    code, said = set_up(root)

    assert code == 0 and 'needs macOS 15 or newer' in said and 'worked before' in said
    assert pretend.built == 1


def test_files_missing_from_the_app_folder_are_named(root, pretend):
    (root / install.SETUP_PINS).unlink()

    code, said = set_up(root)

    assert code == 1 and 'is missing from this folder' in said and 'unzip all of it' in said


# ----- what pip said, in plain words -----

@pytest.mark.parametrize('pip_printed, expected', [
    ("WARNING: Retrying (Retry(total=4, connect=None)) after connection broken by 'NewConnectionError'", 'internet connection'),
    ('ERROR: Could not install packages due to an OSError: HTTPSConnectionPool: Read timed out.', 'internet connection'),
    ('Could not fetch URL https://pypi.org/simple/pip/: There was a problem confirming the ssl certificate: SSLError',
     'internet connection'),
    ('ERROR: Could not install packages due to an OSError: [Errno 28] No space left on device', 'not enough room on the disk'),
    ("ERROR: Could not install packages due to an OSError: [Errno 13] Permission denied: 'x'", 'not allowed to write'),
    ("ERROR: Could not install packages due to an OSError: [WinError 5] Access is denied: 'x'", 'not allowed to write'),
    ('ERROR: Could not find a version that satisfies the requirement onnxruntime==1.23.2 (from versions: 1.24.1)\n'
     'ERROR: No matching distribution found for onnxruntime==1.23.2', 'No matching distribution found for onnxruntime==1.23.2'),
    ('Collecting mss\nERROR: something unusual happened', 'ERROR: something unusual happened'),
    ('', 'without saying why'),
])
def test_what_pip_printed_becomes_one_plain_sentence(pip_printed, expected):
    assert expected in install.explain(pip_printed)


# ----- it runs before anything is installed -----

def test_setting_up_needs_nothing_but_python_itself(tmp_path):
    """The starter runs this with a bare Python. One import of an installed part here and nobody could set up."""
    root = Path(install.__file__).resolve().parent.parent
    bare = ('import sys; sys.path.insert(0, sys.argv[1]); '
            'import fishbot.install, fishbot.instance; from fishbot.settings import default_path; '
            'print(fishbot.install.app_is_running())')

    # -S leaves out everything that was installed: only what comes with Python can be imported.
    own_profile = dict(os.environ, WOW_FISH_YOLO_SETTINGS=str(tmp_path / 'settings.json'))
    result = subprocess.run([sys.executable, '-S', '-c', bare, str(root)], env=own_profile,
                            capture_output=True, text=True, timeout=120)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'False'  # and it could look for a running copy, and found none


# ----- the small tools underneath -----

def test_removing_a_folder_takes_read_only_files_with_it(tmp_path):
    folder = tmp_path / 'old set-up'
    (folder / 'inner').mkdir(parents=True)
    locked = folder / 'inner' / 'read only.txt'
    locked.write_text('x')
    locked.chmod(stat.S_IREAD)

    install.remove(folder)
    install.remove(folder)  # one that is not there is fine too

    assert not folder.exists()


def test_moving_is_tried_again_when_something_holds_the_folder_for_a_moment(tmp_path, monkeypatch):
    source, target = tmp_path / 'from', tmp_path / 'to'
    source.mkdir()
    really_rename = os.rename
    tries = []

    def held_twice(first, second):
        tries.append(first)
        if len(tries) < 3:
            raise PermissionError(13, 'in use')
        really_rename(first, second)

    monkeypatch.setattr(install.os, 'rename', held_twice)
    monkeypatch.setattr(install.time, 'sleep', lambda seconds: None)

    install.move(source, target)

    assert target.is_dir() and len(tries) == 3


def test_moving_gives_up_when_the_folder_stays_held(tmp_path, monkeypatch):
    def held(first, second):
        raise PermissionError(13, 'in use')

    monkeypatch.setattr(install.os, 'rename', held)
    monkeypatch.setattr(install.time, 'sleep', lambda seconds: None)

    with pytest.raises(PermissionError):
        install.move(tmp_path / 'from', tmp_path / 'to')


def test_whether_a_python_still_starts(tmp_path):
    assert install.runs(sys.executable)
    assert not install.runs(tmp_path / 'no python here')


def test_a_real_environment_is_made_by_this_python_and_runs(tmp_path):
    log = []
    install.make_environment(tmp_path / 'new one', tmp_path, log)

    assert install.runs(install.python_in(tmp_path / 'new one'))
    assert '-m venv' in log[0]
    # Not ready yet: nothing has been installed or checked, so it carries no mark.
    (tmp_path / install.PINNED).write_text(LIST_A)
    assert not install.ready(tmp_path / 'new one', tmp_path)


def test_the_real_check_is_asked_of_the_environment_itself(tmp_path):
    root = Path(install.__file__).resolve().parent.parent

    passed, said = install.fits(sys.executable, root, strict=False)

    assert passed and 'Everything it needs is in place.' in said
    assert install.fits(tmp_path / 'no python here', root, strict=True)[0] is False
