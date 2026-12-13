"""The assistant, against a stand-in model server that speaks the OpenAI-compatible API.

No real language model runs in these tests: they check what is sent, and that whatever comes
back is parsed and validated safely.
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fishbot import assistant as assistant_module
from fishbot.assistant import Assistant, AssistantError, parse_answer, review_changes, strip_thinking
from fishbot.service import BotService
from fishbot.settings import Settings, SettingsStore
from tests.test_service import DemoPlatform


class FakeModelServer:
    def __init__(self):
        self.requests = []
        self.models = ['qwen3:8b', 'llama3.2:3b']
        self.answer = json.dumps({'reply': 'Hello.', 'changes': {}})
        self.status = 200
        self.error_body = ''
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def _send(self, status, payload):
                data = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append(('GET', self.path, None))
                if self.path == '/v1/models':
                    return self._send(200, {'object': 'list', 'data': [{'id': name} for name in outer.models]})
                return self._send(404, {'error': 'not found'})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                outer.requests.append(('POST', self.path, body))
                if outer.status != 200:
                    return self._send(outer.status, outer.error_body)
                return self._send(200, {'choices': [{'message': {'role': 'assistant', 'content': outer.answer}}]})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}/v1'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def model_server():
    server = FakeModelServer()
    yield server
    server.close()


@pytest.fixture
def helper(model_server, tmp_path):
    platform = DemoPlatform()
    store = SettingsStore(tmp_path / 'settings.json', platform.SYSTEM)
    store.update({'fishing_key': 'f', 'assistant_enabled': True, 'assistant_url': model_server.url})
    return Assistant(BotService(platform, store))


def ask(helper, text='Set me up'):
    return helper.chat([{'role': 'user', 'content': text}])


def ask_with(helper, messages):
    return helper.chat(messages)


# ----- reading the model's answer -----

def test_strip_thinking_removes_reasoning_blocks():
    assert strip_thinking('<think>\nlong reasoning\n</think>\n\nThe answer.') == 'The answer.'
    assert strip_thinking('The answer.') == 'The answer.'
    assert strip_thinking('Partly said <think>cut off mid thought') == 'Partly said'


@pytest.mark.parametrize('text, reply, changes', [
    ('{"reply": "Done.", "changes": {"cast_seconds": 30}}', 'Done.', {'cast_seconds': 30}),
    ('<think>hmm {"x": 1}</think>{"reply": "Done.", "changes": {}}', 'Done.', {}),
    ('Sure!\n```json\n{"reply": "Done.", "changes": {"scan_area": "center50"}}\n```', 'Done.', {'scan_area': 'center50'}),
    ('{"reply": "Only talking."}', 'Only talking.', {}),
    ('{"changes": {"cpu_threads": 1}}', '', {'cpu_threads': 1}),
    ('{"reply": "Bad changes.", "changes": "none"}', 'Bad changes.', {}),
    ('{"reply": 5, "changes": {}}', '', {}),
    ('Just plain text, no JSON at all.', 'Just plain text, no JSON at all.', {}),
    ('A brace { that is not JSON', 'A brace { that is not JSON', {}),
    ('', '', {}),
])
def test_parse_answer_copes_with_what_models_actually_send(text, reply, changes):
    assert parse_answer(text) == (reply, changes)


def test_review_keeps_valid_new_values_and_explains_the_rest():
    current = Settings(fishing_key='f', cast_seconds=20)

    changes, rejected = review_changes(current, {
        'fishing_key': 'f',            # no change
        'cast_seconds': 30,            # fine
        'confidence': 5,               # out of range
        'scan_area': 'center50',       # fine
        'assistant_url': 'http://evil.example/v1',   # not the model's to change
        'assistant_enabled': False,
        'made_up': 1,
    }, 'windows')

    assert changes == {'cast_seconds': 30, 'scan_area': 'center50'}
    assert set(rejected) == {'confidence', 'assistant_url', 'assistant_enabled', 'made_up'}
    assert rejected['assistant_url'] == 'the assistant may not change this; change it yourself in the settings'


def test_every_suggestable_setting_exists_and_excludes_the_connection():
    names = set(Settings().to_dict())

    assert set(assistant_module.SUGGESTABLE) <= names
    assert not {name for name in assistant_module.SUGGESTABLE if name.startswith('assistant_')}


def test_the_emergency_controls_and_the_permission_are_not_the_assistants_to_change():
    current = Settings(fishing_key='f')

    changes, rejected = review_changes(current, {
        'stop_hotkey': 'f1', 'pause_hotkey': 'f2',      # the keys that stop and pause it
        'pause_on_mouse_move': False,                    # the safeguard that hands the mouse back
        'assistant_remote_consent': 'far.example:1234',  # permission to send to another computer
        'assistant_enabled': True, 'assistant_model': 'other', 'assistant_url': 'http://far.example:1234/v1',
    }, 'windows')

    assert changes == {}
    assert set(rejected) == {'stop_hotkey', 'pause_hotkey', 'pause_on_mouse_move', 'assistant_remote_consent',
                             'assistant_enabled', 'assistant_model', 'assistant_url'}
    assert not {'stop_hotkey', 'pause_hotkey', 'pause_on_mouse_move'} & set(assistant_module.SUGGESTABLE)


def test_the_assistant_can_move_a_limit_but_not_switch_it_off():
    current = Settings(fishing_key='f', stop_after_misses=5, stop_after_minutes=60, stop_after_clicks=0)

    changes, rejected = review_changes(current, {'stop_after_misses': 0, 'stop_after_minutes': 0, 'stop_after_clicks': 0}, 'windows')
    assert changes == {}
    assert rejected == {'stop_after_misses': assistant_module.NOT_OFF, 'stop_after_minutes': assistant_module.NOT_OFF}

    changes, rejected = review_changes(current, {'stop_after_misses': 8, 'stop_after_minutes': 30, 'stop_after_clicks': 200}, 'windows')
    assert changes == {'stop_after_misses': 8, 'stop_after_minutes': 30, 'stop_after_clicks': 200} and rejected == {}


# ----- talking to the server -----

def test_test_reports_an_installed_model(helper, model_server):
    result = helper.test()

    assert result == {'ok': True, 'message': 'Connected. qwen3:8b is ready.', 'models': ['llama3.2:3b', 'qwen3:8b'],
                      'this_computer': True}
    assert model_server.requests == [('GET', '/v1/models', None)]


def test_test_says_how_to_get_a_missing_model(helper, model_server):
    model_server.models = ['llama3.2:3b']

    result = helper.test()

    assert result['ok'] is False
    assert result['message'] == 'Connected, but qwen3:8b is not installed. With Ollama, run: ollama pull qwen3:8b'


def test_test_accepts_the_latest_tag(helper, model_server):
    model_server.models = ['mistral:latest']
    helper._service.store.update({'assistant_model': 'mistral'})

    assert helper.test()['ok'] is True


def test_test_explains_an_unreachable_server(helper, model_server):
    model_server.close()

    result = helper.test()

    assert result['ok'] is False
    assert result['message'].startswith(f'Could not reach {model_server.url}. Is the model server running?')


def test_chat_sends_an_openai_style_request_with_the_bots_context(helper, model_server):
    result = ask(helper, 'Why does it miss?')

    method, path, body = model_server.requests[-1]
    system, user = body['messages']
    assert (method, path) == ('POST', '/v1/chat/completions')
    assert body['model'] == 'qwen3:8b' and body['stream'] is False
    assert (system['role'], user) == ('system', {'role': 'user', 'content': 'Why does it miss?'})
    assert '"fishing_key": "f"' in system['content']
    assert 'scan_area' in system['content'] and 'Allowed: 5 to 60.' in system['content']
    assert 'assistant_url' not in system['content']
    assert system['content'].rstrip().endswith('/no_think')
    assert result == {'reply': 'Hello.', 'changes': {}, 'rejected': {}, 'labels': {}}


def test_no_think_switch_is_only_sent_to_qwen3(helper, model_server):
    helper._service.store.update({'assistant_model': 'llama3.2:3b'})

    ask(helper)

    assert '/no_think' not in model_server.requests[-1][2]['messages'][0]['content']


def test_earlier_answers_are_replayed_in_the_answer_format(helper, model_server):
    helper.chat([{'role': 'user', 'content': 'hi'}, {'role': 'assistant', 'content': 'Hello.'},
                 {'role': 'user', 'content': 'and now?'}])

    sent = model_server.requests[-1][2]['messages']
    assert [message['role'] for message in sent] == ['system', 'user', 'assistant', 'user']
    assert json.loads(sent[2]['content']) == {'reply': 'Hello.', 'changes': {}}


def test_chat_returns_validated_suggestions_without_applying_them(helper, model_server):
    model_server.answer = '<think>They want less CPU.</think>' + json.dumps({
        'reply': 'A smaller area and fewer looks will help.',
        'changes': {'scan_area': 'center50', 'checks_per_second': 4, 'cpu_threads': 99,
                    'assistant_url': 'http://evil.example/v1'}})

    result = ask(helper, 'Use less CPU')

    assert result['reply'] == 'A smaller area and fewer looks will help.'
    assert result['changes'] == {'scan_area': 'center50', 'checks_per_second': 4}
    assert set(result['rejected']) == {'cpu_threads', 'assistant_url'}
    assert result['labels']['scan_area'] == 'How much of the game it watches'
    # Nothing changed: applying is the user's decision.
    assert helper._service.store.settings.scan_area == 'full'
    assert helper._service.store.settings.assistant_url == model_server.url


def test_plain_text_answers_are_shown_as_they_are(helper, model_server):
    model_server.answer = 'Check that the interface is hidden.'

    assert ask(helper)['reply'] == 'Check that the interface is hidden.'


def test_suggestions_without_a_reply_get_a_default_sentence(helper, model_server):
    model_server.answer = json.dumps({'changes': {'cast_seconds': 30}})

    assert ask(helper) == {'reply': 'Here is what I suggest.', 'changes': {'cast_seconds': 30},
                           'rejected': {}, 'labels': {'cast_seconds': 'Wait for a bite'}}


def test_an_empty_answer_is_an_error(helper, model_server):
    model_server.answer = '<think>nothing to say</think>'

    with pytest.raises(AssistantError, match='empty answer'):
        ask(helper)


def test_a_missing_model_is_explained(helper, model_server):
    model_server.status = 404
    model_server.error_body = json.dumps({'error': {'message': 'model "qwen3:8b" not found, try pulling it first'}})

    with pytest.raises(AssistantError, match='ollama pull qwen3:8b'):
        ask(helper)


def test_other_server_errors_are_passed_on(helper, model_server):
    model_server.status = 500
    model_server.error_body = 'out of memory'

    with pytest.raises(AssistantError, match=r'error \(500\). out of memory'):
        ask(helper)


def test_a_malformed_server_reply_is_an_error(helper, model_server):
    model_server.answer = None

    with pytest.raises(AssistantError, match='could not be read'):
        ask(helper)


@pytest.mark.parametrize('messages', [
    None, [], 'hi', [{'role': 'user'}], [{'role': 'system', 'content': 'x'}],
    [{'role': 'user', 'content': ''}], [{'role': 'user', 'content': 'x' * 5000}],
    [{'role': 'user', 'content': '   '}],
    [{'role': 'user', 'content': 'hi'}, {'role': 'assistant', 'content': 'yo'}],
])
def test_bad_conversations_are_refused_before_anything_is_sent(helper, model_server, messages):
    with pytest.raises(AssistantError):
        helper.chat(messages)

    assert model_server.requests == []


def test_a_long_conversation_is_trimmed_instead_of_refused(helper, model_server):
    history = []
    for number in range(30):
        history.append({'role': 'user', 'content': f'question {number}'})
        history.append({'role': 'assistant', 'content': 'x' * 9000})  # longer than a message may be
    history.append({'role': 'user', 'content': 'the latest question'})

    assert ask_with(helper, history)['reply'] == 'Hello.'

    sent = model_server.requests[-1][2]['messages'][1:]
    assert len(sent) <= 20
    assert sent[0]['role'] == 'user'  # never starts with the assistant
    assert sent[-1] == {'role': 'user', 'content': 'the latest question'}
    assert all(len(json.loads(message['content'])['reply']) == 4000 for message in sent if message['role'] == 'assistant')


def test_a_server_that_does_not_speak_http_is_explained(helper):
    import socket

    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)

    def answer_with_garbage():
        connection, _ = listener.accept()
        # Read the whole request first; closing with unread data would reset the connection instead.
        data = b''
        while b'\r\n\r\n' not in data:
            data += connection.recv(65536)
        head, _, body = data.partition(b'\r\n\r\n')
        length = int(re.search(rb'content-length: (\d+)', head.lower()).group(1))
        while len(body) < length:
            body += connection.recv(65536)
        connection.sendall(b'this is not http\r\n\r\n')
        connection.close()

    threading.Thread(target=answer_with_garbage, daemon=True).start()
    helper._service.store.update({'assistant_url': f'http://127.0.0.1:{listener.getsockname()[1]}/v1'})

    with pytest.raises(AssistantError, match='did not answer like a model server'):
        ask(helper)
    listener.close()


def test_chat_is_refused_while_the_assistant_is_off(helper, model_server):
    helper._service.store.update({'assistant_enabled': False})

    with pytest.raises(AssistantError, match='Turn the assistant on first'):
        ask(helper)

    assert model_server.requests == []


# ----- another computer: nothing is sent without permission -----

@pytest.fixture
def far_url(model_server, monkeypatch):
    """The stand-in server, reachable under the name of another computer."""
    import urllib.request
    port = model_server.httpd.server_address[1]
    real = urllib.request.build_opener

    def build(*handlers):
        opener = real(urllib.request.ProxyHandler({}))
        really_open = opener.open

        def open_there(request, timeout=None):
            request.full_url = request.full_url.replace('model.example', '127.0.0.1')
            return really_open(request, timeout=timeout)

        opener.open = open_there
        return opener

    monkeypatch.setattr(assistant_module.urllib.request, 'build_opener', build)
    return f'http://model.example:{port}/v1'


def posts(model_server):
    return [request for request in model_server.requests if request[0] == 'POST']


def test_nothing_is_sent_to_another_computer_without_permission(helper, model_server, far_url):
    helper._service.store.update({'assistant_url': far_url})

    with pytest.raises(AssistantError) as refused:
        ask(helper, 'my secret question')

    assert refused.value.status == 403
    assert str(refused.value) == (f'The assistant is set to another computer ({far_url[7:-3]}). Nothing is sent to it '
                                  'until you allow that under AI assistant in the settings.')
    assert model_server.requests == []                     # not a single request went out
    snapshot = helper._service.snapshot()['assistant']
    assert snapshot == {'this_computer': False, 'other_computer': far_url[7:-3], 'allowed': False}


def test_with_permission_for_that_address_the_question_is_sent(helper, model_server, far_url):
    helper._service.store.update({'assistant_url': far_url})
    _, errors = helper._service.store.update({'assistant_remote_consent': far_url[7:-3]})

    assert errors == {} and ask(helper)['reply'] == 'Hello.'
    assert len(posts(model_server)) == 1
    assert helper._service.snapshot()['assistant']['allowed'] is True


def test_permission_belongs_to_one_address_and_does_not_follow_a_new_one(helper, model_server, far_url):
    store = helper._service.store
    store.update({'assistant_url': far_url})
    store.update({'assistant_remote_consent': far_url[7:-3]})

    store.update({'assistant_url': far_url.replace('model.example', 'other.example')})

    assert store.settings.assistant_remote_consent == ''   # given for the old address, so it is gone
    with pytest.raises(AssistantError, match='Nothing is sent to it'):
        ask(helper)
    assert model_server.requests == []


def test_permission_cannot_be_given_for_an_address_other_than_the_one_in_use(helper, model_server, far_url):
    store = helper._service.store
    store.update({'assistant_url': far_url})

    _, errors = store.update({'assistant_remote_consent': 'somewhere-else.example:9'})

    assert errors == {'assistant_remote_consent': 'does not match the address the assistant is set to'}
    assert store.settings.assistant_remote_consent == ''


def test_a_server_on_this_computer_needs_no_permission(helper, model_server):
    assert helper._service.snapshot()['assistant'] == {'this_computer': True, 'other_computer': '', 'allowed': False}
    assert ask(helper)['reply'] == 'Hello.'                # 127.0.0.1, from the fixture


def test_testing_the_connection_to_another_computer_sends_nothing_of_yours(helper, model_server, far_url):
    helper._service.store.update({'assistant_url': far_url})

    result = helper.test()

    assert result['ok'] is True and result['this_computer'] is False
    assert result['message'] == (f'Connected. qwen3:8b is ready. This server is another computer ({far_url[7:-3]}). '
                                 'Nothing of yours has been sent to it, and nothing will be until you allow it.')
    assert model_server.requests == [('GET', '/v1/models', None)]   # it only asked which models there are


# ----- what is shared, and what never is -----

def test_the_preview_shows_exactly_what_goes_with_the_next_question(helper, model_server):
    helper._service.log('Cast 1.')
    preview = helper.preview()

    ask(helper, 'Why does it miss?')
    system = model_server.requests[-1][2]['messages'][0]['content']

    assert preview['context'] in system                    # word for word
    assert '"fishing_key": "f"' in preview['context'] and '- Cast 1.' in preview['context']
    assert 'Whether a click caught a fish is not known.' in preview['context']
    assert preview['this_computer'] is True and preview['allowed'] is True and preview['encrypted'] is False
    assert preview['address'] == model_server.url and preview['model'] == 'qwen3:8b'
    assert any('never sent a picture' in line for line in preview['never_sent'])
    # Everything in the system message is either the fixed instructions or the previewed lines.
    fixed = system.replace(preview['context'], '')
    assert 'Cast 1.' not in fixed and '"fishing_key"' not in fixed


def test_a_picture_is_never_sent_even_when_there_are_pictures(helper, model_server):
    from tests.test_service import wait_for
    service = helper._service
    try:
        assert service.start(test=True) == []
        assert wait_for(lambda: not service.running, timeout=40)
        assert service.preview_jpeg() is not None and service.snapshot()['clicks']   # there are pictures to be had

        ask(helper, 'What did you see?')
    finally:
        service.shutdown()

    body = model_server.requests[-1][2]
    sent = json.dumps(body)
    assert all(isinstance(message['content'], str) for message in body['messages'])   # words only, no picture parts
    assert set(body) == {'model', 'messages', 'temperature', 'max_tokens', 'stream'}
    assert 'image' not in sent and '/9j/' not in sent and 'base64' not in sent


def test_your_name_and_folder_are_taken_out_of_the_lines_that_are_shared(helper, model_server, monkeypatch):
    from pathlib import Path
    monkeypatch.setattr('fishbot.report.getpass.getuser', lambda: 'jordan')
    monkeypatch.setattr('fishbot.report.host.node', lambda: 'JORDAN-PC')
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: Path('/Users/jordan')))
    helper._service.log('Could not read /Users/jordan/Games/settings on JORDAN-PC for jordan.')

    context = helper.preview()['context']
    ask(helper)

    assert '- Could not read ~/Games/settings on <computer> for <user>.' in context
    assert 'jordan' not in json.dumps(model_server.requests[-1][2]).lower()


def test_the_connection_settings_are_not_part_of_what_is_shared(helper, model_server):
    ask(helper)

    system = model_server.requests[-1][2]['messages'][0]['content']
    assert 'assistant_url' not in system and 'assistant_remote_consent' not in system and model_server.url not in system


# ----- applying a suggestion -----

def test_confirmed_suggestions_are_applied_together(helper, model_server):
    result = helper.apply({'cast_seconds': 30, 'scan_area': 'center50'})

    assert result['applied'] is True and result['rejected'] == {}
    assert (result['settings']['cast_seconds'], result['settings']['scan_area']) == (30, 'center50')
    assert helper._service.store.settings.cast_seconds == 30


def test_one_refused_change_means_none_of_them_is_applied(helper, model_server):
    before = helper._service.store.settings

    result = helper.apply({'cast_seconds': 30, 'stop_hotkey': 'f1', 'pause_on_mouse_move': False, 'stop_after_misses': 0})

    assert result['applied'] is False
    assert result['rejected'] == {'stop_hotkey': assistant_module.NOT_THE_ASSISTANTS,
                                  'pause_on_mouse_move': assistant_module.NOT_THE_ASSISTANTS,
                                  'stop_after_misses': assistant_module.NOT_OFF}
    assert helper._service.store.settings == before          # the page cannot push through what the assistant may not change


def test_applying_nothing_is_refused(helper):
    for nothing in ({}, None, 'cast_seconds'):
        with pytest.raises(AssistantError, match='nothing to apply'):
            helper.apply(nothing)


# ----- the app does not depend on it -----

def test_fishing_works_the_same_while_the_model_server_is_down(helper, model_server):
    from tests.test_service import wait_for
    service = helper._service
    model_server.close()
    model_server.close = lambda: None

    assert helper.test()['ok'] is False                      # said plainly, not raised
    with pytest.raises(AssistantError, match='Is the model server running'):
        ask(helper)
    try:
        assert service.start(test=True) == []                # and fishing is untouched by it
        assert wait_for(lambda: not service.running, timeout=40)
        assert service.snapshot()['test_result'] == 'clicked'
    finally:
        service.shutdown()


def test_a_model_that_is_not_installed_is_explained_and_nothing_breaks(helper, model_server):
    helper._service.store.update({'assistant_model': 'not-installed:1b'})
    model_server.status, model_server.error_body = 404, json.dumps({'error': {'message': 'model "not-installed:1b" not found'}})

    assert helper.test() == {'ok': False, 'models': ['llama3.2:3b', 'qwen3:8b'], 'this_computer': True,
                             'message': 'Connected, but not-installed:1b is not installed. With Ollama, run: ollama pull not-installed:1b'}
    with pytest.raises(AssistantError, match='does not have the model "not-installed:1b"'):
        ask(helper)
