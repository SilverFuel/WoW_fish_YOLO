"""The local web interface: a small HTTP server for this computer only.

The page can start input automation, so the server is strict about who may talk to it:

- it listens on 127.0.0.1 only;
- the Host header must be this server, which defeats DNS rebinding;
- every API call needs a random token that is only handed to the page itself, and a custom
  header that a cross-site form or image cannot send.
"""
from __future__ import annotations

import hmac
import json
import secrets
import socket
import socketserver
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fishbot.assistant import Assistant, AssistantError
from fishbot.settings import LABELS

WEB = Path(__file__).resolve().parent / 'web'
ASSETS = Path(__file__).resolve().parent / 'assets'
STATIC = {'/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
          '/favicon.svg': ('favicon.svg', 'image/svg+xml')}
APP_NAME = 'wow-fish-yolo'
MAX_BODY_BYTES = 64 * 1024
MAX_DISCARD_BYTES = 1024 * 1024  # how much of a refused request is read and dropped so the reply still arrives
MAX_JSON_DEPTH = 32
GONE_AWAY = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)  # the browser closed mid-request
DEFAULT_PORT = 8765
PORT_ATTEMPTS = 20
SECURITY_HEADERS = {
    'Content-Security-Policy': "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'",
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Cache-Control': 'no-store',
}


def nested_deeper_than(data, limit):
    """Whether JSON text nests objects and arrays more than ``limit`` deep (brackets inside strings do not count).

    Checked before parsing, because a parser that recurses can exhaust a thread's stack.
    """
    depth, in_string, escaped = 0, False, False
    for byte in data:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quote
                in_string = False
        elif byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):  # [ {
            depth += 1
            if depth > limit:
                return True
        elif byte in (0x5D, 0x7D):  # ] }
            depth -= 1
    return False


class BadRequest(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class PageServer(ThreadingHTTPServer):
    """The server behind the page. It never shares its port with another program.

    On Windows the usual "reuse address" option lets a second program open a port that is already
    in use, and the two then take turns answering. There the port is asked for exclusively instead,
    so a port that is taken is refused and the next one is tried.

    Python's own page server also asks the system for this computer's name when it starts. The page
    never uses that name, and on some Macs the question takes 35 seconds, so it is not asked here.
    """
    allow_reuse_address = sys.platform != 'win32'

    def server_bind(self):
        if sys.platform == 'win32':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        # A page that is closed or reloaded drops its connections. That is not an error worth a
        # traceback in the console, and it changes nothing for the session, which carries on.
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def port_is_free(port):
    """Whether the page could take this port right now, asked the way the page asks for it.

    It asks and lets go again at once, without listening. "Nothing answers there" is not the same
    as free: a port can be held with nothing listening on it, and the page then moves past it.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == 'win32':
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', port))
    except OSError:
        return False
    finally:
        probe.close()
    return True


class AppServer:
    def __init__(self, service, port=DEFAULT_PORT):
        self.service = service
        self.assistant = Assistant(service)
        self.token = secrets.token_urlsafe(24)
        self.httpd = self._bind(port)
        self.httpd.app = self
        self.port = self.httpd.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}/'

    @staticmethod
    def _bind(port):
        if port == 0:
            return PageServer(('127.0.0.1', 0), Handler)
        for candidate in range(port, port + PORT_ATTEMPTS):
            try:
                return PageServer(('127.0.0.1', candidate), Handler)
            except OSError:
                continue
        raise OSError(f'No free port between {port} and {port + PORT_ATTEMPTS - 1}.')

    def allowed_hosts(self):
        return {f'127.0.0.1:{self.port}', f'localhost:{self.port}'}

    def serve_forever(self):
        self.httpd.serve_forever(poll_interval=0.2)

    def close(self):
        # shutdown() waits for serve_forever, so it must not run on a request thread.
        threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    # ----- API -----

    def api_get(self, path, query):
        if path == '/api/state':
            try:
                since = int(query.get('since', ['0'])[0])
            except ValueError:
                raise BadRequest(400, 'since must be a number') from None
            return self.service.snapshot(since)
        if path == '/api/report/preview':
            return self.service.report_preview()
        if path == '/api/settings/export':
            return self.service.store.exported()
        if path == '/api/assistant/preview':
            return self.assistant.preview()
        raise BadRequest(404, 'Not found')

    def _saved(self, action):
        """Run something that writes the settings file, turning a failed write into a readable problem."""
        try:
            return action()
        except OSError as error:
            raise BadRequest(500, f'The settings file could not be saved ({error.strerror or error}).') from None

    def _settings_reply(self, settings, errors=None, problem='', **more):
        store = self.service.store
        return {'settings': settings.to_dict(), 'errors': errors or {}, 'problem': problem,
                'profiles': store.profiles(), 'has_backup': store.has_backup(), **more}

    def api_post(self, path, body):
        service, store = self.service, self.service.store

        # ----- settings -----
        if path == '/api/settings':
            # One field at a time, as it is picked: each valid one is kept.
            try:
                settings, errors = store.update(body)
            except OSError as error:
                reason = error.strerror or str(error)
                settings = store.settings
                errors = {name: f'is in use now, but the settings file could not be saved ({reason})' for name in body}
            return {'settings': settings.to_dict(), 'errors': errors}
        if path == '/api/settings/save':
            # The Save button: every change is valid and all are kept, or none is.
            changes = body.get('changes')
            if not isinstance(changes, dict):
                raise BadRequest(400, 'changes must be an object')
            settings, errors = self._saved(lambda: store.update(changes, all_or_nothing=True))
            return self._settings_reply(settings, errors, saved=not errors,
                                        labels={name: LABELS.get(name, name) for name in errors})
        if path == '/api/settings/import':
            # Only read and checked here. The page shows what would change, and Save applies it.
            changes, errors, problem = store.check_import(body.get('document'))
            return {'changes': changes, 'errors': errors, 'problem': problem,
                    'labels': {name: LABELS.get(name, name) for name in {**changes, **errors}}}
        if path == '/api/settings/restore':
            settings, problem = self._saved(store.restore_backup)
            return self._settings_reply(settings, problem=problem)
        if path == '/api/profiles/save':
            return self._settings_reply(store.settings, problem=self._saved(lambda: store.save_profile(body.get('name'))))
        if path == '/api/profiles/load':
            settings, errors, problem = self._saved(lambda: store.load_profile(body.get('name')))
            return self._settings_reply(settings, errors, problem)
        if path == '/api/profiles/delete':
            return self._settings_reply(store.settings, problem=self._saved(lambda: store.delete_profile(body.get('name'))))

        # ----- running it -----
        if path == '/api/start':
            return {'problems': service.start(practice=body.get('practice') is True, test=body.get('test') is True)}
        if path == '/api/stop':
            service.stop('Stopped.')
            return {}
        if path == '/api/pause':
            if not isinstance(body.get('paused'), bool):
                raise BadRequest(400, 'paused must be true or false')
            service.set_paused(body['paused'])
            return {}
        if path == '/api/check':
            return service.check_setup()
        if path == '/api/diagnostics/erase':
            return service.erase_history()
        if path == '/api/benchmark':
            measured = service.measure_speed()
            return {'ok': measured['ok'], 'lines': measured['lines']}
        if path == '/api/quit':
            service.stop('Stopped: the app is closing.')
            return {}  # the request handler closes the app once this reply has been sent

        # ----- the assistant -----
        if path == '/api/assistant/test':
            return self.assistant.test()
        if path in ('/api/assistant/chat', '/api/assistant/apply'):
            try:
                if path == '/api/assistant/chat':
                    return self.assistant.chat(body.get('messages'))
                return self.assistant.apply(body.get('changes'))
            except AssistantError as error:
                raise BadRequest(error.status, str(error)) from None
        raise BadRequest(404, 'Not found')


class Handler(BaseHTTPRequestHandler):
    server_version = 'WoWFishYOLO'
    sys_version = ''
    protocol_version = 'HTTP/1.1'
    timeout = 60  # a connection that sends nothing must not hold a thread forever

    @property
    def app(self):
        return self.server.app

    def log_message(self, format, *args):
        pass  # the console is for the fishing log, not for page requests

    # ----- plumbing -----

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload, status=200):
        self._send(status, json.dumps(payload).encode('utf-8'), 'application/json; charset=utf-8')

    def _fail(self, status, message):
        self.close_connection = True
        try:
            self._send_json({'error': message}, status)
        except GONE_AWAY:
            pass

    def _crashed(self):
        """Answer a request that hit a bug, so the page gets a message instead of a dropped connection."""
        traceback.print_exc()
        try:
            self._fail(500, 'Something went wrong in the app. The details are in its console window.')
        except OSError:
            pass

    def _discard(self, length):
        """Read and drop the body of a refused request. Closing on unread data resets the connection,
        and the sender would see a network error instead of the reason."""
        remaining = min(max(length, 0), MAX_DISCARD_BYTES)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 64 * 1024))
            if not chunk:
                break
            remaining -= len(chunk)

    def _check_host(self):
        if self.headers.get('Host', '') not in self.app.allowed_hosts():
            raise BadRequest(403, 'This address is not allowed.')

    def _check_token(self):
        sent = self.headers.get('X-Fishbot-Token', '')
        if not hmac.compare_digest(sent.encode('utf-8'), self.app.token.encode('utf-8')):
            raise BadRequest(403, 'Open the page again from the app; this session is not valid.')

    def _read_json(self):
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            raise BadRequest(415, 'Send JSON.')
        origin = self.headers.get('Origin')
        if origin is not None and origin not in {f'http://{host}' for host in self.app.allowed_hosts()}:
            raise BadRequest(403, 'This origin is not allowed.')

        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            raise BadRequest(411, 'Content-Length is required.') from None
        if not 0 <= length <= MAX_BODY_BYTES:
            self._discard(length)
            raise BadRequest(413, 'The request is too large.')

        data = self.rfile.read(length) or b'{}'
        if nested_deeper_than(data, MAX_JSON_DEPTH):
            raise BadRequest(400, 'The request is not valid JSON.')
        try:
            body = json.loads(data)
        except (ValueError, RecursionError):
            raise BadRequest(400, 'The request is not valid JSON.') from None
        if not isinstance(body, dict):
            raise BadRequest(400, 'The request must be a JSON object.')
        return body

    # ----- routes -----

    def do_GET(self):
        try:
            self._check_host()
            url = urlparse(self.path)

            if url.path == '/api/hello':
                # No token needed: lets a second launch see that the app is already running. It says nothing else.
                return self._send_json({'app': APP_NAME, 'demo': self.app.service.platform.SYSTEM == 'demo'})
            if url.path == '/ready.jpg':
                return self._send(200, (ASSETS / 'demo_calm.jpg').read_bytes(), 'image/jpeg')
            if url.path == '/':
                page = (WEB / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', self.app.token)
                return self._send(200, page.encode('utf-8'), 'text/html; charset=utf-8')
            if url.path in STATIC:
                name, content_type = STATIC[url.path]
                return self._send(200, (WEB / name).read_bytes(), content_type)

            self._check_token()
            if url.path == '/api/preview.jpg':
                picture = self.app.service.preview_jpeg()
                if picture is None:
                    raise BadRequest(404, 'No picture yet.')
                return self._send(200, picture, 'image/jpeg')
            if url.path == '/api/report.zip':
                # Words and numbers only, unless the person chose to put pictures of the game in.
                pictures = parse_qs(url.query).get('pictures', [''])[0] == '1'
                return self._send(200, self.app.service.report_zip(include_pictures=pictures), 'application/zip')
            if url.path == '/api/click.jpg':
                number = parse_qs(url.query).get('id', [''])[0]
                picture = self.app.service.click_jpeg(int(number)) if number.isdigit() else None
                if picture is None:
                    raise BadRequest(404, 'That click is no longer kept.')
                return self._send(200, picture, 'image/jpeg')
            return self._send_json(self.app.api_get(url.path, parse_qs(url.query)))
        except BadRequest as error:
            self._fail(error.status, error.message)
        except GONE_AWAY:
            self.close_connection = True
        except Exception:
            self._crashed()

    def do_POST(self):
        quitting = False
        try:
            self._check_host()
            self._check_token()
            body = self._read_json()
            path = urlparse(self.path).path
            reply = self.app.api_post(path, body)
            quitting = path == '/api/quit'   # asked for and accepted: it closes even if the page has gone by now
            self._send_json(reply)
        except BadRequest as error:
            self._fail(error.status, error.message)
        except GONE_AWAY:
            self.close_connection = True
        except Exception:
            self._crashed()
        finally:
            if quitting:
                self.app.close()  # only now: closing first can end the app before the reply is out
