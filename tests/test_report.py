"""The record of what was seen during the last casts, and the report built from it."""
import io
import json
import zipfile

import re

import numpy as np

from fishbot import report
from fishbot.detector import Detection
from fishbot.vision import Sighting


def sighting(score, width=1920, height=1080, note=''):
    frame = np.full((height, width, 3), 90, dtype=np.uint8)
    return Sighting(frame, Detection(score, 900, 500, 1020, 580), score >= 0.8 and not note, note=note)


def test_looks_are_kept_small_and_spaced_out_but_a_bite_like_look_is_never_skipped():
    recorder = report.CastRecorder()
    for seconds in (1.0, 1.05, 1.1, 1.3, 1.36, 1.6):  # looks come faster than pictures are kept
        recorder.look(1, seconds, sighting(0.02))
    recorder.look(1, 1.63, sighting(0.91))            # right after the last one, but it looks like a bite

    looks = recorder.casts()[0]['looks']

    assert [look['seconds'] for look in looks] == [1.0, 1.3, 1.6, 1.63]
    assert looks[-1]['score'] == 0.91 and looks[-1]['sure_enough'] is True
    assert looks[0]['seen_size'] == [1920, 1080]
    assert looks[0]['box_in_picture'] == [240.0, 133.3, 272.0, 154.7]   # the box, scaled with the picture
    picture = np.frombuffer(looks[0]['jpeg'], dtype=np.uint8)
    assert picture[:2].tobytes() == b'\xff\xd8'


def test_only_the_last_casts_are_kept_and_a_small_window_is_not_enlarged():
    recorder = report.CastRecorder()
    for cast in range(1, 5):
        recorder.look(cast, 1.0, sighting(0.1, width=320, height=180))

    casts = recorder.casts()

    assert [cast['cast'] for cast in casts] == [3, 4]
    assert casts[0]['looks'][0]['box_in_picture'] == [900.0, 500.0, 1020.0, 580.0]


def test_the_report_is_one_file_that_says_what_happened_in_plain_words():
    recorder = report.CastRecorder()
    recorder.look(7, 1.0, sighting(0.03))
    recorder.look(7, 6.4, sighting(0.64))
    recorder.look(7, 9.0, sighting(0.93, note='too close to the edge of the game window'))

    data = report.build('2.0.0', ['Screens: 1920 x 1080 at (0, 0), scaling 150%, main screen'],
                        {'fishing_key': '1', 'confidence': 0.8}, {'state': 'idle', 'casts': 7},
                        [{'time': 0, 'message': 'Cast 7. Waiting for a bite...'}], recorder.casts(),
                        [('click-003-look-score-91', b'\xff\xd8click')], b'\xff\xd8last', include_pictures=True)

    archive = zipfile.ZipFile(io.BytesIO(data))
    names = archive.namelist()
    text = archive.read('report.txt').decode()

    assert 'Version: 2.0.0' in text and 'scaling 150%' in text and 'fishing_key: 1' in text
    assert ('Cast 7: 3 looks from 1.0 s to 9.0 s after casting, each 1920 x 1080 as seen. '
            'Highest score from the vision model: 93% at 9.0 s. '
            'No bite was called. Held back because: too close to the edge of the game window.') in text
    assert 'Cast 7. Waiting for a bite...' in text
    assert 'casts/cast-0007/001-at-06.40s-64pct.jpg' in names
    assert 'clicked/click-003-look-score-91.jpg' in names and 'last-picture.jpg' in names
    looks = json.loads(archive.read('casts/cast-0007/looks.json'))
    assert [look['score'] for look in looks] == [0.03, 0.64, 0.93] and 'jpeg' not in looks[0]


def test_a_report_with_nothing_recorded_still_says_so():
    data = report.build('2.0.0', [], {}, {}, [], [], [], None)

    assert 'No cast has been recorded.' in zipfile.ZipFile(io.BytesIO(data)).read('report.txt').decode()


def test_what_the_bobber_watcher_saw_goes_into_the_report():
    from fishbot.motion import Movement

    def watched(score, movement, by=''):
        look = sighting(score)
        return Sighting(look.frame, look.detection, by != '', movement=movement, by=by)

    recorder = report.CastRecorder()
    recorder.look(3, -0.3, watched(0.0, None))                                   # before the cast: always kept
    recorder.look(3, -0.15, watched(0.0, None))
    recorder.look(3, 1.0, watched(0.0, Movement('looking', None, None, 0.0, False, False)))
    recorder.look(3, 2.0, watched(0.0, Movement('watching', (960, 540), (900, 480, 1020, 600), 0.2, False, True)))
    recorder.look(3, 7.0, watched(0.0, Movement('watching', (960, 540), (900, 480, 1020, 600), 1.6, True, True), by='movement'))

    looks = recorder.casts()[0]['looks']
    data = report.build('2.0.0', [], {}, {}, [], recorder.casts(), [], None)
    text = zipfile.ZipFile(io.BytesIO(data)).read('report.txt').decode()

    assert [look['seconds'] for look in looks] == [-0.3, -0.15, 1.0, 2.0, 7.0]
    assert looks[3]['movement'] == {'phase': 'watching', 'share_of_a_bite': 0.2, 'bite': False, 'bobber_still_there': True,
                                    'bobber_in_picture': [256.0, 144.0]}
    assert looks[4]['spotted_by'] == 'movement'
    assert 'A bite was called at 7.0 s (by its movement).' in text
    # Movement is a multiple of what counts as a bite, never a percentage of sureness.
    assert 'By movement: bobber found at 2.0 s; its strongest movement was 1.60 times what a bite takes.' in text
    assert '%' not in text.split('By movement:')[1].splitlines()[0]


# ----- privacy: what a report holds, and what it leaves out -----

def recorded_cast():
    recorder = report.CastRecorder()
    recorder.look(1, 1.0, sighting(0.03))
    recorder.look(1, 4.0, sighting(0.91))
    return recorder


def test_a_report_holds_no_picture_unless_pictures_were_chosen():
    casts = recorded_cast().casts()
    arguments = ('2.1.0', [], {}, {}, [], casts, [('click-001-look-score-91', b'\xff\xd8click')], b'\xff\xd8last')

    plain = zipfile.ZipFile(io.BytesIO(report.build(*arguments)))
    chosen = zipfile.ZipFile(io.BytesIO(report.build(*arguments, include_pictures=True)))

    assert sorted(plain.namelist()) == ['casts/cast-0001/looks.json', 'report.txt']   # words and numbers only
    assert b'\xff\xd8' not in b''.join(plain.read(name) for name in plain.namelist())
    assert sum(name.endswith('.jpg') for name in chosen.namelist()) == 4            # two looks, one click, the last picture
    # The numbers for each look are the same either way, so a text-only report can still be read.
    assert plain.read('casts/cast-0001/looks.json') == chosen.read('casts/cast-0001/looks.json')


def test_the_person_is_told_how_many_pictures_there_are_before_choosing():
    casts = recorded_cast().casts()

    counted = report.pictures_in(casts, [('click-001', b'12345')], b'123')
    nothing = report.pictures_in([], [], None)

    assert (counted['casts'], counted['clicks'], counted['last']) == (2, 1, True)
    assert counted['bytes'] == sum(len(look['jpeg']) for look in casts[0]['looks']) + 5 + 3
    assert nothing == {'casts': 0, 'clicks': 0, 'last': False, 'bytes': 0}
    assert 'character names' in report.WHAT_PICTURES_SHOW


def test_names_of_the_person_and_the_computer_are_taken_out_of_the_text():
    hide = [(re.compile(re.escape(r'C:\Users\Jordan'), re.IGNORECASE), '~'),
            (re.compile(r'(?<![A-Za-z0-9])Jordan(?![A-Za-z0-9])', re.IGNORECASE), '<user>'),
            (re.compile(r'(?<![A-Za-z0-9])JORDANS-PC(?![A-Za-z0-9])', re.IGNORECASE), '<computer>')]

    text = report.redact("Permission denied: 'c:\\users\\jordan\\AppData\\x.json' for jordan on Jordans-PC; "
                         "Jordanian waters are untouched", hide)

    assert text == "Permission denied: '~\\AppData\\x.json' for <user> on <computer>; Jordanian waters are untouched"


def test_this_computers_own_names_do_not_reach_the_report(monkeypatch, tmp_path):
    home = tmp_path / 'somebody-quite-unique'
    home.mkdir()
    monkeypatch.setattr(report.Path, 'home', classmethod(lambda cls: home))
    monkeypatch.setattr(report.getpass, 'getuser', lambda: 'somebody-quite-unique')
    monkeypatch.setattr(report.host, 'node', lambda: 'the-den-pc')

    text = report.text('2.1.0', [f'Settings folder: {home / "WoWFishYOLO"}'], {}, {},
                       [{'time': 0, 'message': f"Stopped because something went wrong: cannot open {home / 'x.bin'} on the-den-pc"}], [])

    assert 'somebody-quite-unique' not in text and 'the-den-pc' not in text
    assert '<computer>' in text and 'Settings folder: ~' in text


def test_where_the_assistant_runs_is_said_but_its_address_is_not():
    text = report.text('2.1.0', [], {'assistant_url': 'https://models.example-family.net:8443/v1', 'assistant_remote_consent':
                                     'models.example-family.net:8443', 'assistant_model': 'qwen3:8b'}, {}, [], [])
    local = report.text('2.1.0', [], {'assistant_url': 'http://localhost:11434/v1', 'assistant_remote_consent': ''}, {}, [], [])

    assert 'example-family' not in text
    assert 'assistant_url: another computer (address left out)' in text and 'assistant_remote_consent: given' in text
    assert 'assistant_url: this computer' in local and 'assistant_remote_consent: not given' in local


# ----- one session per report -----

def test_a_new_session_never_mixes_with_the_one_before():
    recorder = report.CastRecorder()
    recorder.start_session('first')
    recorder.look(1, 1.0, sighting(0.1))
    recorder.look(1, 2.0, sighting(0.1))

    recorder.start_session('second')       # its first cast is "cast 1" as well
    recorder.look(1, 1.0, sighting(0.2))

    casts = recorder.casts()
    assert recorder.session == 'second'
    assert [(cast['cast'], [look['score'] for look in cast['looks']]) for cast in casts] == [(1, [0.2])]


def test_the_report_names_its_session():
    text = report.text('2.1.0', [], {}, {}, [], [], session='20261213-101500-ab12')

    assert 'Session: 20261213-101500-ab12' in text
    assert 'Session: none yet' in report.text('2.1.0', [], {}, {}, [], [])


def test_erasing_drops_what_was_recorded_and_recording_carries_on():
    recorder = recorded_cast()

    recorder.erase()
    assert recorder.casts() == []

    recorder.look(2, 1.0, sighting(0.1))
    assert [cast['cast'] for cast in recorder.casts()] == [2]


def test_a_look_that_arrives_after_its_session_was_replaced_is_dropped(monkeypatch):
    # The picture is shrunk outside the lock. If the session is replaced meanwhile, it must not land in the new one.
    recorder = report.CastRecorder()
    recorder.start_session('first')
    recorder.look(1, 1.0, sighting(0.1))
    real_encode = report.cv2.imencode

    def replaced_meanwhile(*arguments):
        recorder.start_session('second')
        return real_encode(*arguments)

    monkeypatch.setattr(report.cv2, 'imencode', replaced_meanwhile)
    recorder.look(1, 2.0, sighting(0.1))

    assert recorder.casts() == []


def test_the_home_folder_is_hidden_with_either_kind_of_slash(monkeypatch):
    # On Windows the same folder is written C:\\Users\\jordan by one program and C:/Users/jordan by the next.
    from pathlib import PureWindowsPath
    monkeypatch.setattr(report.getpass, 'getuser', lambda: 'jordan')
    monkeypatch.setattr(report.host, 'node', lambda: 'DEN-PC')
    monkeypatch.setattr(report.Path, 'home', classmethod(lambda cls: PureWindowsPath('C:/Users/jordan')))

    hidden = report.redact('Read C:\\Users\\jordan\\AppData\\x.json, then c:/users/jordan/Games/y.json.')

    assert hidden == 'Read ~\\AppData\\x.json, then ~/Games/y.json.'
    assert 'jordan' not in hidden.lower()


def test_a_computer_named_after_its_person_is_hidden_whole(monkeypatch):
    # "JORDAN-PC" holds the user name. Hiding the user name first would leave "<user>-PC" behind.
    monkeypatch.setattr(report.getpass, 'getuser', lambda: 'jordan')
    monkeypatch.setattr(report.host, 'node', lambda: 'JORDAN-PC')
    monkeypatch.setattr(report.Path, 'home', classmethod(lambda cls: report.Path('/Users/jordan')))

    hidden = report.redact('Could not read /Users/jordan/Games/settings on JORDAN-PC for jordan (jordan-pc.local).')

    assert hidden == 'Could not read ~/Games/settings on <computer> for <user> (<computer>.local).'
