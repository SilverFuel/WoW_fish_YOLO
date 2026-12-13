"""The page's requests for settings, profiles, reports and the assistant, over real sockets.

Also what happens when the browser goes away in the middle of things.
"""
import io
import json
import socket
import time
import zipfile

import pytest

from tests.test_server import app, call, call_json  # noqa: F401  (app is a fixture)
from tests.test_service import wait_for


def post(app, path, body=None):
    return call_json(app, 'POST', path, {} if body is None else body)


def get(app, path):
    return call_json(app, 'GET', path)


def settings_of(app):
    return app.service.store.settings


# ----- saving -----

def test_save_keeps_every_change_or_none_of_them(app):
    status, reply = post(app, '/api/settings/save', {'changes': {'cast_seconds': 30, 'confidence': 5, 'fishing_key': 'f'}})

    assert status == 200 and reply['saved'] is False
    assert reply['errors'] == {'confidence': 'must be between 50% and 95%'}
    assert reply['labels'] == {'confidence': 'Score needed to count as a bite'}
    assert (settings_of(app).cast_seconds, settings_of(app).fishing_key) == (20, '')   # the two good ones were not kept either

    status, reply = post(app, '/api/settings/save', {'changes': {'cast_seconds': 30, 'confidence': 0.7, 'fishing_key': 'f'}})

    assert status == 200 and reply['saved'] is True and reply['errors'] == {}
    assert (reply['settings']['cast_seconds'], reply['settings']['confidence'], reply['settings']['fishing_key']) == (30, 0.7, 'f')
    assert reply['has_backup'] is False                                    # the first save had nothing before it to keep


def test_save_needs_a_set_of_changes(app):
    for body in ({}, {'changes': None}, {'changes': [1]}, {'changes': 'x'}):
        assert post(app, '/api/settings/save', body) == (400, {'error': 'changes must be an object'})


def test_a_settings_file_that_cannot_be_written_is_said_plainly(app, monkeypatch):
    def full_disk(keep_backup=True):
        raise OSError(28, 'No space left on device')

    monkeypatch.setattr(app.service.store, '_save', full_disk)

    assert post(app, '/api/settings/save', {'changes': {'cast_seconds': 30}}) == (
        500, {'error': 'The settings file could not be saved (No space left on device).'})
    assert post(app, '/api/profiles/save', {'name': 'Mine'}) == (
        500, {'error': 'The settings file could not be saved (No space left on device).'})


# ----- going back -----

def test_restore_goes_back_to_the_settings_before_the_last_save(app):
    post(app, '/api/settings/save', {'changes': {'cast_seconds': 30}})
    post(app, '/api/settings/save', {'changes': {'cast_seconds': 45}})
    assert get(app, '/api/state')[1]['has_backup'] is True

    status, reply = post(app, '/api/settings/restore')

    assert status == 200 and reply['problem'] == '' and reply['settings']['cast_seconds'] == 30
    assert settings_of(app).cast_seconds == 30


def test_restore_with_nothing_to_go_back_to_says_so(app):
    status, reply = post(app, '/api/settings/restore')

    assert status == 200 and reply['problem'] == 'There is no earlier version of your settings to go back to.'


# ----- import and export -----

def test_export_and_import_round_trip_without_changing_anything_by_themselves(app):
    post(app, '/api/settings/save', {'changes': {'fishing_key': 'f', 'cast_seconds': 33, 'spot_bites_by': 'movement'}})
    status, document = get(app, '/api/settings/export')
    assert status == 200 and document['app'] == 'wow-fish-yolo' and document['schema'] == 2
    assert document['settings']['cast_seconds'] == 33

    post(app, '/api/settings/save', {'changes': {'cast_seconds': 20, 'spot_bites_by': 'both'}})
    status, reply = post(app, '/api/settings/import', {'document': document})

    assert status == 200 and reply['problem'] == '' and reply['errors'] == {}
    assert reply['changes'] == {'cast_seconds': 33, 'spot_bites_by': 'movement'}       # what would change, and only that
    assert reply['labels'] == {'cast_seconds': 'Wait for a bite', 'spot_bites_by': 'How it spots a bite'}
    assert settings_of(app).cast_seconds == 20                                         # nothing is applied by reading a file


def test_import_reads_a_file_from_the_previous_version(app):
    old = {'fishing_key': 'g', 'stop_after_catches': 40, 'cast_seconds': 25}           # 2.0.0: flat, and the old name

    status, reply = post(app, '/api/settings/import', {'document': old})

    assert status == 200 and reply['problem'] == ''
    assert reply['changes'] == {'fishing_key': 'g', 'stop_after_clicks': 40, 'cast_seconds': 25}


@pytest.mark.parametrize('document, problem', [
    ([1, 2], 'That file cannot be used: it is not a settings file.'),
    (None, 'That file cannot be used: it is not a settings file.'),
    ({'app': 'something-else', 'schema': 2, 'settings': {}}, 'That file cannot be used: it was made by a different program.'),
    ({'app': 'wow-fish-yolo', 'schema': 9, 'settings': {}},
     'That file cannot be used: it was made by a newer version of WoW Fish YOLO (settings version 9; this one reads up to 2).'),
    ({'app': 'wow-fish-yolo', 'schema': 2, 'settings': 'x'}, 'That file cannot be used: it holds no settings.'),
])
def test_import_refuses_what_is_not_a_settings_file_and_says_why(app, document, problem):
    status, reply = post(app, '/api/settings/import', {'document': document})

    assert status == 200 and reply == {'changes': {}, 'errors': {}, 'problem': problem, 'labels': {}}


def test_import_reports_bad_values_and_keeps_the_good_ones(app):
    status, reply = post(app, '/api/settings/import', {'document': {'cast_seconds': 500, 'checks_per_second': 8, 'made_up': 1}})

    assert reply['changes'] == {'checks_per_second': 8}
    assert set(reply['errors']) == {'cast_seconds', 'made_up'}


def test_permission_to_send_to_another_computer_is_never_taken_from_a_file(app):
    document = {'app': 'wow-fish-yolo', 'schema': 2,
                'settings': {'assistant_url': 'http://far.example:1234/v1', 'assistant_remote_consent': 'far.example:1234'}}

    status, reply = post(app, '/api/settings/import', {'document': document})

    assert reply['changes'] == {'assistant_url': 'http://far.example:1234/v1'}
    assert 'assistant_remote_consent' not in reply['changes'] and reply['errors'] == {}


# ----- profiles -----

def test_profiles_are_saved_loaded_and_deleted(app):
    post(app, '/api/settings/save', {'changes': {'fishing_key': 'f', 'cast_seconds': 30}})
    status, reply = post(app, '/api/profiles/save', {'name': 'Lake'})
    assert status == 200 and reply['problem'] == '' and reply['profiles'] == ['Lake']

    post(app, '/api/settings/save', {'changes': {'cast_seconds': 50}})
    post(app, '/api/profiles/save', {'name': 'coast'})
    assert get(app, '/api/state')[1]['profiles'] == ['coast', 'Lake']

    status, reply = post(app, '/api/profiles/load', {'name': 'Lake'})
    assert reply['problem'] == '' and reply['settings']['cast_seconds'] == 30 and settings_of(app).cast_seconds == 30

    status, reply = post(app, '/api/profiles/delete', {'name': 'Lake'})
    assert reply['problem'] == '' and reply['profiles'] == ['coast']
    assert post(app, '/api/profiles/load', {'name': 'Lake'})[1]['problem'] == 'That profile no longer exists.'
    assert post(app, '/api/profiles/delete', {'name': 'Lake'})[1]['problem'] == 'That profile no longer exists.'


@pytest.mark.parametrize('name, problem', [('', 'Give the profile a name.'), ('   ', 'Give the profile a name.'),
                                           (None, 'Give the profile a name.'), (7, 'Give the profile a name.'),
                                           ('x' * 41, 'A profile name can be up to 40 characters.'),
                                           ('a\nb', 'A profile name can be up to 40 characters.')])
def test_a_profile_needs_a_usable_name(app, name, problem):
    status, reply = post(app, '/api/profiles/save', {'name': name})

    assert status == 200 and reply['problem'] == problem and reply['profiles'] == []


def test_a_profile_does_not_carry_the_assistants_settings(app):
    post(app, '/api/settings/save', {'changes': {'assistant_enabled': True, 'assistant_model': 'mine:1b'}})
    post(app, '/api/profiles/save', {'name': 'A'})
    post(app, '/api/settings/save', {'changes': {'assistant_enabled': False, 'assistant_model': 'other:2b', 'cast_seconds': 44}})

    post(app, '/api/profiles/load', {'name': 'A'})

    settings = settings_of(app)
    assert settings.cast_seconds == 20                                     # the profile's fishing settings came back
    assert (settings.assistant_enabled, settings.assistant_model) == (False, 'other:2b')   # where information goes did not move


# ----- the report -----

def run_a_test_cast(app):
    post(app, '/api/settings', {'fishing_key': 'f', 'checks_per_second': 15})
    assert post(app, '/api/start', {'test': True}) == (200, {'problems': []})
    assert wait_for(lambda: not app.service.running, timeout=40)
    app.service.wait(5)


def test_the_report_can_be_read_before_it_is_saved_and_has_no_pictures_unless_asked(app):
    run_a_test_cast(app)

    status, preview = get(app, '/api/report/preview')
    response, plain = call(app, 'GET', '/api/report.zip')
    _, with_pictures = call(app, 'GET', '/api/report.zip?pictures=1')

    assert status == 200 and preview['text'].startswith('WoW Fish YOLO')
    assert preview['pictures']['clicks'] == 1 and preview['pictures']['casts'] > 0 and preview['pictures']['last'] is True
    assert 'Pictures show your game window' in preview['what_pictures_show']
    assert response.getheader('Content-Type') == 'application/zip'
    plain_names = zipfile.ZipFile(io.BytesIO(plain)).namelist()
    assert 'report.txt' in plain_names and not any(name.endswith('.jpg') for name in plain_names)
    assert zipfile.ZipFile(io.BytesIO(plain)).read('report.txt').decode() == preview['text']   # what was shown is what is saved
    assert sum(name.endswith('.jpg') for name in zipfile.ZipFile(io.BytesIO(with_pictures)).namelist()) >= 3
    for anything_else in ('?pictures=0', '?pictures=true', '?pictures=yes', '?pictures='):
        names = zipfile.ZipFile(io.BytesIO(call(app, 'GET', '/api/report.zip' + anything_else)[1])).namelist()
        assert not any(name.endswith('.jpg') for name in names)             # only an explicit 1 puts pictures in


def test_the_diagnostic_history_is_erased_on_request(app):
    run_a_test_cast(app)

    assert post(app, '/api/diagnostics/erase') == (200, {'erased': True})

    status, preview = get(app, '/api/report/preview')
    assert preview['pictures'] == {'casts': 0, 'clicks': 0, 'last': False, 'bytes': 0}
    assert call(app, 'GET', '/api/preview.jpg')[0].status == 404
    state = get(app, '/api/state')[1]
    assert state['clicks'] == [] and [entry['message'] for entry in state['log']] == ['The diagnostic history was erased.']


# ----- the assistant -----

def test_what_the_assistant_would_be_sent_can_be_read_first(app):
    status, preview = get(app, '/api/assistant/preview')

    assert status == 200 and preview['this_computer'] is True and preview['allowed'] is True
    assert preview['context'].startswith('Current settings: {')
    assert preview['address'] == 'http://localhost:11434/v1'


def test_the_assistant_is_refused_another_computer_until_it_is_allowed(app):
    post(app, '/api/settings/save', {'changes': {'assistant_enabled': True, 'assistant_url': 'http://far.example:1234/v1'}})

    status, reply = post(app, '/api/assistant/chat', {'messages': [{'role': 'user', 'content': 'hello'}]})

    assert status == 403
    assert reply == {'error': 'The assistant is set to another computer (far.example:1234). Nothing is sent to it '
                              'until you allow that under AI assistant in the settings.'}
    state = get(app, '/api/state')[1]
    assert state['assistant'] == {'this_computer': False, 'other_computer': 'far.example:1234', 'allowed': False}


def test_suggestions_applied_through_the_page_are_checked_again(app):
    status, reply = post(app, '/api/assistant/apply', {'changes': {'cast_seconds': 30, 'stop_hotkey': 'f1'}})
    assert status == 200 and reply['applied'] is False and set(reply['rejected']) == {'stop_hotkey'}
    assert (settings_of(app).cast_seconds, settings_of(app).stop_hotkey) == (20, 'f9')

    status, reply = post(app, '/api/assistant/apply', {'changes': {'cast_seconds': 30}})
    assert status == 200 and reply['applied'] is True and settings_of(app).cast_seconds == 30

    assert post(app, '/api/assistant/apply', {'changes': {}}) == (400, {'error': 'There is nothing to apply.'})
    assert post(app, '/api/assistant/apply', {}) == (400, {'error': 'There is nothing to apply.'})


def test_an_assistant_that_cannot_be_reached_is_an_answer_not_a_crash(app):
    closed = socket.socket()
    closed.bind(('127.0.0.1', 0))
    port = closed.getsockname()[1]
    closed.close()                                                         # nothing listens here now
    post(app, '/api/settings/save', {'changes': {'assistant_enabled': True, 'assistant_url': f'http://127.0.0.1:{port}/v1'}})

    status, reply = post(app, '/api/assistant/test')
    assert status == 200 and reply['ok'] is False and 'Is the model server running?' in reply['message']

    status, reply = post(app, '/api/assistant/chat', {'messages': [{'role': 'user', 'content': 'hello'}]})
    assert status == 502 and 'Is the model server running?' in reply['error']

    assert get(app, '/api/state')[0] == 200                                # and the app carries on as before
    run_a_test_cast(app)
    assert get(app, '/api/state')[1]['test_result'] == 'clicked'


# ----- every one of them needs the page's token -----

@pytest.mark.parametrize('method, path', [
    ('GET', '/api/report/preview'), ('GET', '/api/settings/export'), ('GET', '/api/assistant/preview'),
    ('GET', '/api/report.zip?pictures=1'),
    ('POST', '/api/settings/save'), ('POST', '/api/settings/import'), ('POST', '/api/settings/restore'),
    ('POST', '/api/profiles/save'), ('POST', '/api/profiles/load'), ('POST', '/api/profiles/delete'),
    ('POST', '/api/diagnostics/erase'), ('POST', '/api/assistant/apply'),
])
def test_the_new_requests_are_refused_without_the_token(app, method, path):
    status, reply = call_json(app, method, path, {} if method == 'POST' else None, token=False)

    assert status == 403 and reply == {'error': 'Open the page again from the app; this session is not valid.'}


# ----- the browser goes away -----

def hang_up_mid_request(app, request, reset=True):
    """Send a request and close the connection without reading the answer, as a closed tab does.

    With ``reset`` the connection is torn down, not closed tidily. Windows then throws away what was
    sent and not yet read, so a request that has to arrive is sent with ``reset=False``.
    """
    connection = socket.create_connection(('127.0.0.1', app.port), timeout=5)
    connection.sendall(request)
    if reset:
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b'\x01\x00\x00\x00\x00\x00\x00\x00')
    connection.close()


def test_a_browser_that_goes_away_mid_request_leaves_no_trace_and_breaks_nothing(app, capfd):
    host = f'Host: 127.0.0.1:{app.port}\r\nX-Fishbot-Token: {app.token}\r\n'
    for _ in range(25):
        hang_up_mid_request(app, f'GET /api/state HTTP/1.1\r\n{host}\r\n'.encode())
        hang_up_mid_request(app, f'GET /api/report.zip?pictures=1 HTTP/1.1\r\n{host}\r\n'.encode())
        hang_up_mid_request(app, b'GET /api/sta')                          # not even a whole request line
        hang_up_mid_request(app, f'POST /api/check HTTP/1.1\r\n{host}Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{{}}'.encode())
    time.sleep(0.5)

    assert get(app, '/api/state')[0] == 200                                # still answering
    captured = capfd.readouterr()
    assert 'Traceback' not in captured.err and 'Traceback' not in captured.out


def test_the_session_carries_on_without_the_page_and_the_stop_key_still_stops_it(app):
    post(app, '/api/settings', {'fishing_key': 'f', 'checks_per_second': 15})
    post(app, '/api/start')
    assert wait_for(lambda: app.service.snapshot()['stats']['clicks'] >= 1)
    cursor = get(app, '/api/state')[1]['log_cursor']

    for _ in range(10):                                                    # the tab is closed in the middle of its requests
        hang_up_mid_request(app, f'GET /api/state?since={cursor} HTTP/1.1\r\nHost: 127.0.0.1:{app.port}\r\nX-Fishbot-Token: {app.token}\r\n\r\n'.encode())
    clicks = app.service.snapshot()['stats']['clicks']
    assert wait_for(lambda: app.service.snapshot()['stats']['clicks'] > clicks, timeout=30)   # nobody is watching; it still fishes

    app.service.platform.keys_down = {'f9'}                                # and the stop key does not need the page
    assert wait_for(lambda: not app.service.running, timeout=5)

    status, state = get(app, '/api/state')                                 # a page opened again gets the whole story
    assert state['message'] == 'Stopped with F9.' and state['state'] == 'idle'
    assert any('Stopped with F9.' in entry['message'] for entry in state['log'])


def test_quit_closes_the_app_even_if_the_page_has_gone_before_the_answer(app):
    # The page asks to quit and is gone before the answer. The request itself has to arrive, which a torn-down
    # connection does not promise on Windows, so the page closes its end tidily here, as a browser does.
    hang_up_mid_request(app, (f'POST /api/quit HTTP/1.1\r\nHost: 127.0.0.1:{app.port}\r\nX-Fishbot-Token: {app.token}\r\n'
                              'Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{}').encode(), reset=False)

    app.thread.join(10)

    assert not app.thread.is_alive()
