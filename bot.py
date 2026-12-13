"""WoW Fish YOLO: a fishing bot for World of Warcraft.

    python bot.py              open the page in your browser (this is the normal way)
    python bot.py --demo       the same, with a pretend game: nothing is pressed or clicked
    python bot.py --console    no page: start fishing now with your saved settings, CTRL+C stops
    python bot.py --check      check that everything it needs is installed, and stop

Starting it a second time just opens the page of the copy that is already running.
"""
import argparse
import json
import signal
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

OLDEST_PYTHON = (3, 11)
# A copy that has only just started needs a while before its page is up: a moment on most computers, a
# good deal longer on a first start or a busy one. A second start waits this long for it, at most.
WAIT_FOR_OTHER_COPY_SEC = 120.0
ASK_ITS_PAGE_EVERY_SEC = 5.0
STARTERS = 'Start on Windows.bat or Start on Mac.command'


def python_problem():
    """Why this Python cannot run the app, in words; '' if it can. Checked before anything else is loaded."""
    if sys.version_info[:2] < OLDEST_PYTHON:
        return (f'WoW Fish YOLO needs Python {OLDEST_PYTHON[0]}.{OLDEST_PYTHON[1]} or newer, and this is Python '
                f'{sys.version_info[0]}.{sys.version_info[1]}. Start it with its starter instead: {STARTERS}.')
    return ''


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--demo', action='store_true', help='use a pretend game; nothing is pressed or clicked')
    parser.add_argument('--console', action='store_true', help='no page: start fishing now, stop with CTRL+C')
    parser.add_argument('--practice', action='store_true', help='with --console: only watch, never press or click')
    parser.add_argument('--check', action='store_true', help='check that everything it needs is installed, and stop')
    parser.add_argument('--port', type=int, default=None, help='port for the page (default 8765)')
    parser.add_argument('--no-browser', action='store_true', help='do not open the browser; print the address instead')
    parser.add_argument('--settings', help='settings file to use (default: your user profile)')
    parser.add_argument('--fishing-key', help='the key you cast with, e.g. f')
    parser.add_argument('--lure-key', help='the key your lure is on; switches the lure on')
    parser.add_argument('--lure-minutes', type=int, help='how long a lure lasts')
    return parser.parse_args(argv)


def changes_from(args):
    changes = {}
    if args.fishing_key is not None:
        changes['fishing_key'] = args.fishing_key
    if args.lure_key is not None:
        changes.update(lure_key=args.lure_key, lure_enabled=True)
    if args.lure_minutes is not None:
        changes['lure_minutes'] = args.lure_minutes
    return changes


def already_running(port, demo):
    """The address of a copy that is already running in the same mode, or None.

    A copy that found its usual port taken sits on one of the next few, so those are asked as well,
    up to the first port that is free: a running copy would have taken that one. Free is asked the
    way the page asks for a port, because a port can be taken with nothing listening on it, and the
    page moves past such a port too.
    """
    from fishbot.server import APP_NAME, PORT_ATTEMPTS, port_is_free

    directly = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # this computer, never a proxy
    for candidate in range(port, port + PORT_ATTEMPTS):
        if port_is_free(candidate):
            return None

        address = f'http://127.0.0.1:{candidate}/'
        try:
            with directly.open(address + 'api/hello', timeout=1.5) as response:
                hello = json.loads(response.read().decode('utf-8'))
        except (OSError, ValueError):
            continue  # some other program has this port
        if isinstance(hello, dict) and hello.get('app') == APP_NAME and hello.get('demo') == demo:
            return address
    return None


def show_running_copy(address, open_browser):
    print('WoW Fish YOLO is already running. Opening its page.')
    if open_browser:
        webbrowser.open(address)
    else:
        print(f'The page: {address}')
    return 0


def environment_folder():
    """The folder of the environment this runs from, or None when it was not started from one of its own."""
    return Path(sys.prefix) if sys.prefix != sys.base_prefix else None


def note_that_it_started():
    """Leave a mark in the environment this runs from, so the set-up knows its newest one works.

    The starter keeps the set-up from before an update until the app has started once with the new one.
    """
    environment = environment_folder()
    if environment is None:
        return
    try:
        (environment / 'started-ok').touch()
    except OSError:
        pass


def ask_for_a_new_set_up():
    """Mark the environment this runs from as broken, so that the starter builds a fresh one next time.

    The starter trusts an environment that carries a copy of the list it was built from. Taking that
    copy away is all it takes; the broken environment itself is kept until the fresh one works.
    Returns whether there was an environment of its own to mark.
    """
    environment = environment_folder()
    if environment is None:
        return False
    try:
        (environment / 'requirements.installed').unlink()
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


class StopAsked(KeyboardInterrupt):
    """The system asked the app to end (the same as CTRL+C, but not typed by a person)."""


def stop_when_asked_to_end(service):
    """Make sure the fishing loop is told to stop before the process ends, however the end is asked for.

    Returns a function that puts things back the way they were.
    """
    def end(signal_number, frame):
        raise StopAsked()

    replaced = {}
    for name in ('SIGTERM', 'SIGBREAK', 'SIGHUP'):
        number = getattr(signal, name, None)
        if number is None:
            continue
        try:
            replaced[number] = signal.signal(number, end)
        except (ValueError, OSError):  # only the main thread may do this; without it CTRL+C and Quit still work
            pass

    undo_console = _stop_when_the_console_closes(service) if sys.platform == 'win32' else (lambda: None)

    def undo():
        undo_console()
        for number, before in replaced.items():
            try:
                signal.signal(number, before)
            except (ValueError, OSError):
                pass

    return undo


def _stop_when_the_console_closes(service):
    """Windows: closing the text window, logging off or shutting down ends the process within seconds,
    without CTRL+C. Stop fishing first, so no key is left held and nothing more is sent."""
    try:
        import ctypes

        closing = (2, 5, 6)  # the window was closed, the person is logging off, Windows is shutting down

        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        def on_event(event):
            if event in closing:
                service.stop('Stopped: the app is closing.')
                service.wait(3)
            return 0  # not handled here: Windows carries on with what it does next

        if not ctypes.windll.kernel32.SetConsoleCtrlHandler(on_event, 1):
            return lambda: None
        return lambda: ctypes.windll.kernel32.SetConsoleCtrlHandler(on_event, 0)
    except Exception:  # never in the way of starting
        return lambda: None


def run_console(service, practice):
    problems = service.start(practice=practice)
    if problems:
        for problem in problems:
            print(problem)
        return 1

    note_that_it_started()
    undo = stop_when_asked_to_end(service)
    try:
        while service.running:
            service.wait(0.2)
    except StopAsked:
        service.stop('Stopped: the app is closing.')
    except KeyboardInterrupt:
        service.stop('Stopped with CTRL+C.')
    finally:
        service.shutdown()  # the loop is told to stop and given a moment to, whatever ended the wait
        undo()
    return 0


def run_page(service, port, open_browser, claim=None):
    from fishbot.server import AppServer

    try:
        server = AppServer(service, port)
    except OSError as error:
        print(f'The page could not start: {error}')
        return 1

    if claim is not None:
        claim.say_where(server.url)
    note_that_it_started()
    print('WoW Fish YOLO is running.')
    print(f'The page: {server.url}')
    print('Keep this window open while you fish. To quit, press Quit on the page or close this window.')
    if open_browser:
        try:
            webbrowser.open(server.url)
        except Exception as error:  # no browser is no reason to stop: the address is printed above
            print(f'The browser did not open by itself ({error}). Type the address above into it.')

    undo = stop_when_asked_to_end(service)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # Fishing first, so nothing more is pressed or clicked; then the page; then the signals.
        service.shutdown()
        server.httpd.server_close()
        undo()
    return 0


def claim_the_only_copy(args, port, settings_path):
    """Become the one running copy, or say which copy already is.

    Returns (claim, exit code): a claim to keep and None, or None and the code to end with.
    The real game has one lock for the whole user account, whatever settings file or port is used,
    because two copies would both press keys. The pretend game presses nothing, so it only has
    to be the one copy on its port, and takes no lock at all in the text window or on a port of its own choosing.
    """
    from fishbot import instance
    from fishbot.settings import default_path

    if args.demo:
        if args.console or not port:
            return None, None
        folder, name = Path(settings_path).parent, instance.demo_name(port)
    else:
        folder, name = default_path().parent, instance.REAL

    waiting_since = asked_its_page = time.monotonic()
    said_it_waits = False
    while True:
        claim = instance.claim(folder, name)
        if claim is not None:
            if claim.problem:
                print(f'It could not make sure this is the only copy running ({claim.problem}). Do not start a second one.')
            if args.console:
                claim.say_where(instance.NO_PAGE)  # so a second start can say so at once, without waiting for a page
            return claim, None

        if args.console:
            print('WoW Fish YOLO is already running. Close that copy first: two copies would both press keys.')
            return None, 1
        address = instance.where(folder, name)
        if address == instance.NO_PAGE:
            print('WoW Fish YOLO is already running, in a text window without a page. Close that copy first.')
            return None, 1
        # The other copy writes its address down once its page is up. Now and then its page is asked as
        # well, in case the address could not be written; not more often, so as not to be in its way.
        if not address and port and time.monotonic() - asked_its_page >= ASK_ITS_PAGE_EVERY_SEC:
            address = already_running(port, args.demo)
            asked_its_page = time.monotonic()
        if address:
            return None, show_running_copy(address, not args.no_browser)

        # No page yet. The other copy is still starting, which takes longer on some computers than on
        # others, so this waits for as long as that copy is there. If it ends, the next turn takes its place.
        if time.monotonic() - waiting_since >= WAIT_FOR_OTHER_COPY_SEC:
            print('WoW Fish YOLO is already starting in another window, and its page is not up yet. '
                  'Give it a moment, then start it again.')
            return None, 1
        if not said_it_waits:
            print('WoW Fish YOLO is already starting in another window. Waiting for its page...')
            said_it_waits = True
        time.sleep(0.25)


def say_each_line_at_once():
    """Show every line as soon as it is said, also when the text goes to a file or to another program.

    In a window Python does that by itself. Sent anywhere else, it would keep the lines back until
    there are many of them, and "WoW Fish YOLO is running" would only show when the app ends.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError, OSError):
            pass  # a stand-in for the screen has nothing to set


def main(argv=None):
    say_each_line_at_once()
    problem = python_problem()
    if problem:
        print(problem)
        return 1

    args = parse_arguments(argv)
    if args.check:
        from fishbot import selfcheck
        return selfcheck.main([])

    from fishbot import platforms
    from fishbot.server import DEFAULT_PORT
    from fishbot.settings import SettingsStore, default_path

    port = DEFAULT_PORT if args.port is None else args.port
    settings_path = args.settings or default_path()

    if not args.console and port:
        running = already_running(port, args.demo)
        if running:
            return show_running_copy(running, not args.no_browser)

    claim, code = claim_the_only_copy(args, port, settings_path)
    if code is not None:
        return code

    try:
        try:
            platform = platforms.load(demo=args.demo)
            from fishbot.service import BotService
        except platforms.UnsupportedSystem as error:
            print(error)
            return 1
        except Exception as error:  # a missing or broken part: say which, not a page of traceback
            missing = getattr(error, 'name', None) or type(error).__name__
            print(f'WoW Fish YOLO could not start: a part it needs is missing or broken ({missing}: {error}).')
            if isinstance(error, ImportError) and ask_for_a_new_set_up():
                print(f'Double-click the starter again ({STARTERS}): it sets everything up afresh.')
            else:
                print('To see what is wrong: python bot.py --check')
            print('More help: docs/install.md')
            return 1

        store = SettingsStore(settings_path, platform.SYSTEM)
        for notice in store.notices:  # a settings file that was brought up to date, or could not be used
            print(notice)
        try:
            _, errors = store.update(changes_from(args))
        except OSError as error:
            print(f'Your settings could not be saved to {store.path} ({error.strerror or error}). They apply to this run only.')
            errors = {}
        if errors:
            for name, message in errors.items():
                print(f'{name}: {message}')
            return 2

        service = BotService(platform, store)
        if args.console:
            return run_console(service, args.practice)
        return run_page(service, port, not args.no_browser, claim)
    finally:
        if claim is not None:
            claim.release()


if __name__ == '__main__':
    sys.exit(main())
