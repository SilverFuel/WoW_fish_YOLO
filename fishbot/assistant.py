"""Optional helper that talks to a language model, normally one running on this computer.

It speaks the OpenAI-compatible chat API, which Ollama, LM Studio and llama.cpp all provide, so
any local model works; the default is Qwen3 8B on Ollama. The app works the same with it off.

What it may and may not do:

- It is sent words only: the question, the fishing settings, the numbers of the session and the
  last few lines of the log. It is never sent a picture, and there is no code path that could.
- A server on another computer is sent nothing until the person has allowed that address.
- It may answer and *suggest* setting changes. Suggestions go through the same validation as the
  settings form and are only applied when the person confirms them.
- It may not touch the stop and pause keys, the "let go when I move the mouse" safeguard, or its
  own connection and permission settings, and it may not switch a limit off.

The model never controls the game and is never part of the fishing loop.
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import urllib.error
import urllib.request

from fishbot import report
from fishbot.settings import LABELS, RANGES, apply_changes, is_this_computer, other_computer

TIMEOUT_SEC = 180
TEST_TIMEOUT_SEC = 8
MAX_MESSAGES = 20
MAX_MESSAGE_CHARS = 4000
MAX_REPLY_TOKENS = 700
LOG_LINES_SHARED = 15

# The settings the model may suggest, with the values it may use. Absent on purpose: the stop and
# pause keys and the mouse safeguard (the emergency controls), and everything about the assistant
# itself (where information is sent, and the permission to send it).
SUGGESTABLE = {
    'fishing_key': 'key the Fishing spell is bound to, e.g. "f", "1", "space"',
    'lure_enabled': 'true or false',
    'lure_key': 'key the lure is bound to',
    'lure_minutes': 'how long one lure lasts',
    'cast_seconds': 'how long to wait for a bite before casting again (default 20)',
    'confidence': 'the score the vision model must give before it counts as a bite, as a fraction (default 0.8)',
    'scan_area': '"full" (whole window, most reliable), "center75" (about a third less CPU) or "center50" (about 60% less)',
    'spot_bites_by': '"both" (default), "movement" (finds the bobber after the cast and watches it for the burst of a bite; '
                     'works in Classic, where the trained model often does not) or "look" (the trained model only)',
    'checks_per_second': 'how often it looks at the game (default 5)',
    'cpu_threads': 'CPU threads for the vision model (default 2)',
    'stop_after_minutes': 'stop after this many minutes, counted from Start and including pauses; 0 = no limit',
    'stop_after_clicks': 'stop after this many clicks on the bobber, 0 = no limit; a simple way to stop before the bags fill up',
    'stop_after_misses': 'stop after this many casts in a row with no bite seen (default 5)',
}

# Limits the person set. The model may move them, but not switch them off (0).
LIMITS = ('stop_after_minutes', 'stop_after_clicks', 'stop_after_misses')
NOT_THE_ASSISTANTS = 'the assistant may not change this; change it yourself in the settings'
NOT_OFF = 'the assistant may not switch a limit off; change it yourself under Session limits'

SENT = ('The question you type, and the earlier questions and answers of this conversation.',
        'Your fishing settings: keys, timings, detection and limits.',
        'Which system this is, what the app is doing, and the numbers of the current or last session.',
        f'The last {LOG_LINES_SHARED} lines of the activity log, with your user name and computer name taken out.')
NEVER_SENT = ('Pictures of your game or screen. The assistant is never sent a picture.',
              'Your files, your user name, your computer name, or anything from the game itself.')

GUIDE = """You are the built-in helper of WoW Fish YOLO, a fishing bot for World of Warcraft that runs on the user's own computer.
You help the user set the bot up and fix problems. You cannot see the screen or the game and you cannot press keys.
You can only answer and suggest setting changes; the user decides whether to apply them.

How the bot works:
- It presses the fishing key, then looks at the game window a few times a second. When it spots a bite it
  right-clicks the bobber. Auto Loot must be on in the game.
- It spots a bite two ways (setting spot_bites_by): by its look, with a small vision model trained on the
  Cataclysm version, which often fails in Classic; and by movement, where it finds the bobber after the cast
  and watches that spot for the burst of a bite. The score needed (confidence) only applies to the look.
  Movement needs a few calm looks first, so a bite in the first two or three seconds of a cast is missed.
- It only sends keys and clicks while the game is the window in front.
- The vision model was trained in first-person view with the game interface hidden (Alt+Z).
- The app counts what it did: casts, clicks on the bobber, casts with no bite seen, interrupted casts. It cannot
  see whether a click caught a fish, so never tell the user how many fish were caught.
- The page has three set-up steps: pick the fishing key, "Check my game" (shows what the bot sees) and
  "Do one test cast" (exactly one cast, then it shows what it clicked). The other options are under Settings,
  in the sections General, Detection, Performance, Session limits, Diagnostics and AI assistant.
- "Practice" only watches and never presses or clicks. It always goes by the look of a splash, whatever
  spot_bites_by says, because movement needs the bot's own cast to know where the bobber is.
- It stops by itself when things stop looking like fishing: several casts in a row with no bite seen, bites that
  come too soon or always on the same spot, constant recasting, or a black screen. It pauses when the user
  moves the mouse. The stop key (F9 unless changed) stops it at any moment.

Common problems:
- No bite seen on any cast: not in first-person view; interface not hidden; the bobber lands outside the watched
  area (use "full"); wrong fishing key; the score needed is too high (try 0.7); cast_seconds shorter than the real
  cast; in Classic, use "movement" or "both".
- Full bags: the bot cannot see the bags and does nothing with what is in them. When they are full it keeps
  casting and clicking, but nothing more is kept. Advise emptying the bags first and setting stop_after_clicks
  or stop_after_minutes.
- Nothing happens: the game is not the window in front; on macOS the Accessibility permission is missing;
  on Windows the game runs as administrator and the bot does not.
- The preview is black on macOS: the Screen Recording permission is missing.
- High CPU use: a smaller scan_area, fewer checks_per_second, fewer cpu_threads, or "movement", which does not
  load the vision model at all.

Rules:
- Keep answers short and in plain language.
- Suggest changes only when the user asks for them or they clearly fix the problem described.
- Only use the settings listed below, with values in the allowed range.
- You cannot change the stop key, the pause key, the "let go when I move the mouse" safeguard or anything about
  the assistant itself, and you cannot switch a limit off. If the user wants that, tell them where it is in Settings.
- For a first run or after a problem, tell the user to press "Practice" on the page.
- Do not help with hiding the bot from the game or its operator. Say you cannot help with that.
"""

ANSWER_FORMAT = """Answer with one JSON object and nothing else:
{"reply": "<what to tell the user>", "changes": {"<setting>": <new value>}}
Use {} for "changes" when no setting should change.
"""


class AssistantError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def strip_thinking(text):
    """Remove the reasoning block that thinking models such as Qwen3 put before the answer."""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
    if '<think>' in text:  # the answer was cut off while the model was still thinking
        text = text.split('<think>', 1)[0]
    return text.strip()


def parse_answer(text):
    """Split the model's text into (reply, changes). Text that is not the JSON asked for is the reply."""
    text = strip_thinking(text)
    decoder = json.JSONDecoder()

    for start, character in enumerate(text):
        if character != '{':
            continue
        try:
            candidate, _ = decoder.raw_decode(text[start:])
        except ValueError:
            continue
        if isinstance(candidate, dict) and ('reply' in candidate or 'changes' in candidate):
            reply = candidate.get('reply')
            changes = candidate.get('changes')
            return (reply.strip() if isinstance(reply, str) else '',
                    changes if isinstance(changes, dict) else {})

    return text, {}


def review_changes(settings, proposed, system):
    """Check proposed changes. Returns (changes that are valid and new, {name: why it was rejected}).

    This is the one place that decides what the assistant may change. It is used when the model
    answers and again when the person applies a suggestion, so the page cannot let more through.
    """
    allowed = {name: value for name, value in proposed.items() if name in SUGGESTABLE}
    rejected = {name: NOT_THE_ASSISTANTS for name in proposed if name not in SUGGESTABLE}

    updated, errors = apply_changes(settings, allowed, system)
    rejected.update(errors)
    for name in LIMITS:
        # A limit that is on stays on; one that is off (0) may stay off, which changes nothing.
        if name in allowed and name not in errors and getattr(updated, name) == 0 and getattr(settings, name) != 0:
            rejected[name] = errors[name] = NOT_OFF
    changes = {name: getattr(updated, name) for name in allowed
               if name not in errors and getattr(updated, name) != getattr(settings, name)}
    return changes, rejected


def describe_settings():
    lines = []
    for name, meaning in SUGGESTABLE.items():
        allowed = f' Allowed: {RANGES[name][0]} to {RANGES[name][1]}.' if name in RANGES else ''
        lines.append(f'- {name}: {meaning}.{allowed}')
    return '\n'.join(lines)


class Assistant:
    def __init__(self, service):
        self._service = service

    # ----- talking to the model server -----

    def _request(self, path, payload=None, timeout=TIMEOUT_SEC):
        settings = self._service.store.settings
        url = f'{settings.assistant_url}{path}'
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        request = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})

        # A server on this computer must be reached directly, never through a system proxy.
        local = is_this_computer(url)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if local else urllib.request.build_opener()

        try:
            with opener.open(request, timeout=timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', 'replace')[:300]
            if error.code == 404 and 'model' in detail.lower():
                raise AssistantError(502, f'The server does not have the model "{settings.assistant_model}". '
                                          f'With Ollama, run: ollama pull {settings.assistant_model}') from None
            raise AssistantError(502, f'The model server answered with an error ({error.code}). {detail}'.strip()) from None
        except (TimeoutError, socket.timeout):
            raise AssistantError(504, 'The model took too long to answer. Try a smaller model.') from None
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            if isinstance(getattr(error, 'reason', None), (TimeoutError, socket.timeout)):
                raise AssistantError(504, 'The model took too long to answer. Try a smaller model.') from None
            raise AssistantError(502, f'Could not reach {settings.assistant_url}. Is the model server running? '
                                      f'({getattr(error, "reason", error)})') from None
        except http.client.HTTPException as error:
            raise AssistantError(502, f'{settings.assistant_url} did not answer like a model server '
                                      f'({type(error).__name__}). Check the address.') from None
        except ValueError:
            raise AssistantError(502, 'The model server sent an answer that could not be read.') from None

    def test(self):
        settings = self._service.store.settings
        try:
            listing = self._request('/models', timeout=TEST_TIMEOUT_SEC)
        except AssistantError as error:
            return {'ok': False, 'message': str(error), 'models': []}

        entries = listing.get('data') if isinstance(listing, dict) else None
        models = sorted(str(entry.get('id')) for entry in entries or [] if isinstance(entry, dict) and entry.get('id'))
        wanted = settings.assistant_model
        installed = wanted in models or f'{wanted}:latest' in models

        if installed:
            message = f'Connected. {wanted} is ready.'
        elif models:
            message = f'Connected, but {wanted} is not installed. With Ollama, run: ollama pull {wanted}'
        else:
            message = 'Connected, but the server lists no models.'
        remote = other_computer(settings.assistant_url)
        if remote:
            # Asking which models it has sends nothing of the person's. Saying so is part of the answer.
            message += (f' This server is another computer ({remote}). ' +
                        ('You have allowed questions, settings and activity lines to be sent to it.'
                         if self._allowed() else 'Nothing of yours has been sent to it, and nothing will be until you allow it.'))
        return {'ok': installed, 'message': message, 'models': models, 'this_computer': not remote}

    # ----- where it goes, and what goes -----

    def _allowed(self):
        """Whether the server may be sent anything: always on this computer, elsewhere only with permission."""
        settings = self._service.store.settings
        remote = other_computer(settings.assistant_url)
        return not remote or settings.assistant_remote_consent == remote

    def _context(self):
        """The lines about this computer's session that go with every question. Words only."""
        snapshot = self._service.snapshot()
        settings = self._service.store.settings
        current = {name: getattr(settings, name) for name in SUGGESTABLE}
        stats = snapshot['stats']
        hide = report._names_to_hide()
        recent = [report.redact(entry['message'], hide) for entry in snapshot['log'][-LOG_LINES_SHARED:]]
        return [
            f'Current settings: {json.dumps(current)}',
            f'System: {snapshot["platform"]["label"]}. Bot state: {snapshot["state"]}.',
            f'Last or current session: {stats["casts"]} casts, {stats["clicks"]} clicks on the bobber '
            f'({stats["by_look"]} by look, {stats["by_movement"]} by movement), {stats["missed"]} casts with no bite seen, '
            f'{stats["interrupted"]} interrupted. Whether a click caught a fish is not known.',
            'Recent activity:' if recent else 'Recent activity: none yet.',
            *[f'- {line}' for line in recent],
        ]

    def preview(self):
        """Exactly what would go to the model server with the next question, for the person to read first."""
        settings = self._service.store.settings
        remote = other_computer(settings.assistant_url)
        return {'this_computer': not remote, 'other_computer': remote, 'allowed': self._allowed(),
                'address': settings.assistant_url, 'model': settings.assistant_model,
                'encrypted': settings.assistant_url.lower().startswith('https://'),
                'sent': list(SENT), 'never_sent': list(NEVER_SENT),
                'context': '\n'.join(self._context()),
                'also': 'Fixed instructions about how this app works are sent too. They hold nothing about you.'}

    # ----- chat -----

    def _system_prompt(self):
        settings = self._service.store.settings
        prompt = '\n'.join([
            GUIDE,
            'Settings you may suggest:',
            describe_settings(),
            '',
            *self._context(),
            '',
            ANSWER_FORMAT,
        ])
        # Qwen3 thinks out loud by default, which is slow on a home computer; this is its off switch.
        if 'qwen3' in settings.assistant_model.lower():
            prompt += '/no_think\n'
        return prompt

    @staticmethod
    def _tidy_messages(messages):
        """Check the conversation and cut it down to what is sent: recent, starting with the user."""
        if not isinstance(messages, list) or not messages:
            raise AssistantError(400, 'Send at least one message.')
        for message in messages:
            if (not isinstance(message, dict) or message.get('role') not in ('user', 'assistant')
                    or not isinstance(message.get('content'), str) or not message['content'].strip()):
                raise AssistantError(400, 'A message is missing or empty.')
        if messages[-1]['role'] != 'user':
            raise AssistantError(400, 'The last message must be yours.')
        if len(messages[-1]['content']) > MAX_MESSAGE_CHARS:
            raise AssistantError(400, f'That message is too long. Keep it under {MAX_MESSAGE_CHARS} characters.')

        recent = messages[-MAX_MESSAGES:]
        while recent[0]['role'] != 'user':  # chat templates expect the user to speak first
            recent = recent[1:]
        return [{'role': message['role'], 'content': message['content'][:MAX_MESSAGE_CHARS]} for message in recent]

    def chat(self, messages):
        settings = self._service.store.settings
        if not settings.assistant_enabled:
            raise AssistantError(409, 'Turn the assistant on first.')
        if not self._allowed():
            raise AssistantError(403, f'The assistant is set to another computer ({other_computer(settings.assistant_url)}). '
                                      'Nothing is sent to it until you allow that under AI assistant in the settings.')
        messages = self._tidy_messages(messages)

        conversation = [{'role': 'system', 'content': self._system_prompt()}]
        for message in messages:
            content = message['content']
            if message['role'] == 'assistant':
                # Show the model its earlier answers in the format it is asked to keep using.
                content = json.dumps({'reply': content, 'changes': {}})
            conversation.append({'role': message['role'], 'content': content})

        answer = self._request('/chat/completions', {
            'model': settings.assistant_model, 'messages': conversation,
            'temperature': 0.2, 'max_tokens': MAX_REPLY_TOKENS, 'stream': False})

        try:
            text = answer['choices'][0]['message']['content']
        except (KeyError, IndexError, TypeError):
            raise AssistantError(502, 'The model server sent an answer that could not be read.') from None
        if not isinstance(text, str):
            raise AssistantError(502, 'The model server sent an answer that could not be read.')

        reply, proposed = parse_answer(text)
        changes, rejected = review_changes(settings, proposed, self._service.platform.SYSTEM)
        if not reply:
            if not changes and not rejected:
                raise AssistantError(502, 'The model returned an empty answer. Try again, or try a different model.')
            reply = 'Here is what I suggest.'

        return {'reply': reply, 'changes': changes, 'rejected': rejected,
                'labels': {name: LABELS.get(name, name) for name in {**changes, **rejected}}}

    def apply(self, proposed):
        """Apply suggestions the person has confirmed. All of them, or none.

        They are checked here again, so nothing the assistant may not change gets through even if
        the page asks for it. Returns {'applied', 'settings', 'rejected', 'labels'}.
        """
        store = self._service.store
        if not isinstance(proposed, dict) or not proposed:
            raise AssistantError(400, 'There is nothing to apply.')
        changes, rejected = review_changes(store.settings, proposed, self._service.platform.SYSTEM)
        if not rejected and changes:
            try:
                _, errors = store.update(changes, all_or_nothing=True)
            except OSError as error:
                raise AssistantError(500, 'The changes are in use now, but the settings file could not be saved '
                                          f'({error.strerror or error}).') from None
            rejected = dict(errors)
        return {'applied': not rejected, 'settings': store.settings.to_dict(), 'rejected': rejected,
                'labels': {name: LABELS.get(name, name) for name in {**changes, **rejected}}}
