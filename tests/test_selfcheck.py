"""The check that everything the app needs is installed and fits together (python bot.py --check)."""
import importlib.metadata
import re
import sys
from pathlib import Path

import pytest

from fishbot import selfcheck
from fishbot.selfcheck import NOTE, OK, PROBLEM

ROOT = Path(__file__).resolve().parent.parent
THIS_SYSTEM = sys.platform


def levels(findings):
    return [finding.level for finding in findings]


def the_one(findings, text):
    found = [finding for finding in findings if text in finding.text]
    assert len(found) == 1, [finding.text for finding in findings]
    return found[0]


# ----- versions -----

@pytest.mark.parametrize('version, expected', [
    ('2.5.5', (2, 5, 5)), ('312', (312,)), ('5.1.0.95', (5, 1, 0, 95)), ('1.32.0rc1', (1, 32, 0)), ('nonsense', ()),
])
def test_the_numbers_of_a_version(version, expected):
    assert selfcheck.numbers(version) == expected


@pytest.mark.parametrize('version, wanted, expected', [
    ('1.17', '1.17', True), ('1.17.0', '1.17', True), ('1.32.0', '1.17', True), ('1.9', '1.17', False),
    ('312', '306', True), ('305', '306', False), ('4.9.0.80', '4.9', True), ('4.8.1.78', '4.9', False),
])
def test_new_enough(version, wanted, expected):
    assert selfcheck.at_least(version, wanted) is expected


# ----- the pinned list -----

def test_the_pinned_list_is_read_for_this_system_only(tmp_path):
    pinned = tmp_path / 'requirements.txt'
    pinned.write_text(
        '# a comment\n'
        'mss==10.2.0\n'
        '    # via -r requirements.in\n'
        f"here-only==1.0 ; sys_platform == '{THIS_SYSTEM}'\n"
        f"elsewhere-only==2.0 ; sys_platform != '{THIS_SYSTEM}'\n"
        "Odd_Name.Part==3.0 ; python_full_version >= '3.0'\n"
        'not-pinned>=1.0\n'
        '--index-url https://example.invalid/simple\n')

    assert selfcheck.pinned_here(pinned) == {'mss': '10.2.0', 'here-only': '1.0', 'odd-name-part': '3.0'}


def test_a_pinned_list_that_is_missing_or_unreadable_says_so_instead_of_guessing(tmp_path):
    assert selfcheck.pinned_here(tmp_path / 'not there.txt') is None

    broken = tmp_path / 'requirements.txt'
    broken.write_text('mss==10.2.0 ; this is not a marker\n')
    assert selfcheck.pinned_here(broken) is None


def test_every_part_the_app_uses_is_pinned_to_one_exact_version():
    """Nothing in the list the starter installs from may float: that is what makes a set-up repeatable."""
    lines = [line.split(' #')[0].strip() for line in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines()]
    lines = [line for line in lines if line and not line.startswith('#')]

    assert lines, 'requirements.txt is empty'
    for line in lines:
        assert re.fullmatch(r'[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9.]*( ?;.+)?', line), f'not an exact version: {line}'

    pins = selfcheck.pinned_here()
    wanted = dict(selfcheck.EVERYWHERE)
    wanted.update(selfcheck.ON_WINDOWS if THIS_SYSTEM == 'win32' else selfcheck.ON_A_MAC if THIS_SYSTEM == 'darwin' else {})
    for name in wanted:
        assert name in pins, f'{name} is not pinned for this system'
        assert selfcheck.at_least(pins[name], selfcheck.NEEDS[name]), f'{name} is pinned older than the app needs'


def test_the_tools_that_install_the_parts_are_pinned_too():
    lines = [line.strip() for line in (ROOT / 'requirements-setup.txt').read_text(encoding='utf-8').splitlines()]
    pins = dict(line.split('==') for line in lines if line and not line.startswith('#'))

    assert set(pins) == {'pip', 'setuptools', 'wheel', 'packaging'}
    assert all(re.fullmatch(r'[0-9][0-9.]*', version) for version in pins.values())


def test_the_short_list_and_the_full_list_name_the_same_parts():
    """requirements.txt is made from requirements.in; one changed without the other is a mistake."""
    def names(path):
        found = set()
        for line in (ROOT / path).read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                found.add(re.sub(r'[-_.]+', '-', re.split(r'[=;\s]', line)[0]).lower())
        return found

    def versions(path):
        found = set()
        for line in (ROOT / path).read_text(encoding='utf-8').splitlines():
            line = line.split(';')[0].strip()
            if line and not line.startswith('#') and '==' in line:
                name, version = line.split('==')
                found.add((re.sub(r'[-_.]+', '-', name).lower(), version.strip()))
        return found

    assert names('requirements.in') <= names('requirements.txt')
    assert versions('requirements.in') <= versions('requirements.txt')


# ----- Python -----

@pytest.mark.parametrize('version, level, text', [
    ((3, 10), PROBLEM, 'needs Python 3.11 or newer'),
    ((3, 11), OK, 'Python 3.11 is one it works with'),
    ((3, 14), OK, 'Python 3.14 is one it works with'),
    ((3, 15), NOTE, 'newer than the ones it has been tried with'),
])
def test_the_python_version_is_checked(version, level, text):
    findings = []
    selfcheck._python(findings, version)

    assert levels(findings) == [level]
    assert text in findings[0].text


# ----- the parts -----

def check_parts(strict=False, pins=None, system='linux'):
    findings = []
    selfcheck._parts(findings, strict, selfcheck.pinned_here() if pins is None else pins, system)
    return findings


def pretend_version(monkeypatch, name, version):
    real = importlib.metadata.version

    def lookup(asked):
        if asked == name:
            if version is None:
                raise importlib.metadata.PackageNotFoundError(asked)
            return version
        return real(asked)

    monkeypatch.setattr(selfcheck.importlib.metadata, 'version', lookup)


def test_what_is_installed_here_passes():
    findings = selfcheck.run()

    assert selfcheck.passed(findings), selfcheck.report(findings)
    assert the_one(findings, 'The model file loads and answers').level == OK


def test_a_part_that_is_missing_is_a_problem(monkeypatch):
    pretend_version(monkeypatch, 'mss', None)

    assert the_one(check_parts(), 'mss is not installed').level == PROBLEM


def test_a_part_that_is_too_old_is_a_problem(monkeypatch):
    pretend_version(monkeypatch, 'onnxruntime', '1.16.3')

    finding = the_one(check_parts(), 'onnxruntime 1.16.3 is too old')
    assert finding.level == PROBLEM and 'needs 1.17 or newer' in finding.text


def test_another_version_than_the_tested_one_is_worth_a_note_but_not_in_the_way(monkeypatch):
    pretend_version(monkeypatch, 'mss', '10.3.0')

    finding = the_one(check_parts(pins={'mss': '10.2.0'}), 'mss is 10.3.0')
    assert finding.level == NOTE and 'tested with 10.2.0' in finding.text


def test_right_after_setting_up_it_has_to_be_exactly_the_tested_version(monkeypatch):
    pretend_version(monkeypatch, 'mss', '10.3.0')

    assert the_one(check_parts(strict=True, pins={'mss': '10.2.0'}), 'mss is 10.3.0').level == PROBLEM


def test_a_part_that_is_there_but_does_not_load_is_a_problem(monkeypatch):
    real = selfcheck.importlib.import_module

    def broken(name, *arguments):
        if name == 'mss':
            raise ImportError('DLL load failed while importing mss')
        return real(name, *arguments)

    monkeypatch.setattr(selfcheck.importlib, 'import_module', broken)

    finding = the_one(check_parts(), 'does not load')
    assert finding.level == PROBLEM and 'DLL load failed' in finding.text


def test_without_the_list_of_tested_versions_it_says_what_it_could_not_check():
    findings = []
    selfcheck._parts(findings, False, None, 'linux')
    assert the_one(findings, 'could not be read').level == NOTE

    findings = []
    selfcheck._parts(findings, True, None, 'linux')
    assert the_one(findings, 'could not be read').level == PROBLEM


def test_the_parts_for_windows_and_for_a_mac_are_only_asked_for_there(monkeypatch):
    asked = []
    real = importlib.metadata.version

    def lookup(name):
        asked.append(name)
        try:
            return real(name)
        except importlib.metadata.PackageNotFoundError:
            return '999'

    monkeypatch.setattr(selfcheck.importlib.metadata, 'version', lookup)
    monkeypatch.setattr(selfcheck.importlib, 'import_module', lambda name, *arguments: None)

    check_parts(system='linux')
    assert 'pywin32' not in asked and 'pyobjc-core' not in asked
    check_parts(system='win32')
    assert 'pywin32' in asked and 'psutil' in asked and 'pyobjc-core' not in asked
    asked.clear()
    check_parts(system='darwin')
    assert 'pyobjc-framework-quartz' in asked and 'pywin32' not in asked


# ----- the model file -----

def check_model(monkeypatch, path):
    monkeypatch.setattr(selfcheck, 'MODEL', path)
    findings = []
    selfcheck._pictures_and_model(findings)
    return findings


def test_a_missing_model_file_is_a_problem(monkeypatch, tmp_path):
    finding = the_one(check_model(monkeypatch, tmp_path / 'splash.onnx'), 'The model file is missing')
    assert finding.level == PROBLEM and 'Download the app again' in finding.text


def test_a_model_file_that_did_not_download_whole_is_a_problem(monkeypatch, tmp_path):
    stub = tmp_path / 'splash.onnx'
    stub.write_text('version https://git-lfs.github.com/spec/v1\n')

    assert the_one(check_model(monkeypatch, stub), 'did not download whole').level == PROBLEM


def test_a_model_file_that_is_not_a_model_is_a_problem(monkeypatch, tmp_path):
    rubbish = tmp_path / 'splash.onnx'
    rubbish.write_bytes(b'\0' * (selfcheck.SMALLEST_MODEL_BYTES + 1))

    assert the_one(check_model(monkeypatch, rubbish), 'could not be used').level == PROBLEM


# ----- what a person sees -----

def test_the_report_says_plainly_whether_it_is_all_right(capsys):
    fine = [selfcheck.Finding(OK, 'numpy 2.5.5'), selfcheck.Finding(NOTE, 'worth knowing')]
    wrong = fine + [selfcheck.Finding(PROBLEM, 'mss is not installed.')]

    assert selfcheck.report(fine)[-1] == 'Everything it needs is in place.'
    lines = selfcheck.report(wrong)
    assert lines[2] == 'PROBLEM mss is not installed.'
    assert 'Something is not right' in lines[-1] and 'docs/install.md' in lines[-1]


def test_the_check_ends_with_0_when_all_is_well_and_1_when_not(monkeypatch, capsys):
    assert selfcheck.main([]) == 0
    assert 'Everything it needs is in place.' in capsys.readouterr().out

    monkeypatch.setattr(selfcheck, 'run', lambda strict=False: [selfcheck.Finding(PROBLEM, 'mss is not installed.')])
    assert selfcheck.main(['--strict']) == 1
    assert 'PROBLEM mss is not installed.' in capsys.readouterr().out
