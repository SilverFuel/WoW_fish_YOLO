"""How long each part of starting the app takes on this computer: one start alone, then two at the same moment.

    python tools/start_timing.py

It follows the steps of bot.py with the pretend game, on a port of its own, and closes everything again
at once: nothing is pressed or clicked, no browser opens, and your settings are not touched.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def one_start(folder):
    """The steps of bot.py, each one timed. Prints them as one line of JSON."""
    steps, last = [], time.perf_counter()

    def done(name):
        nonlocal last
        now = time.perf_counter()
        steps.append((name, round((now - last) * 1000)))
        last = now

    import socket

    import bot
    from fishbot import instance, platforms
    from fishbot.server import AppServer
    from fishbot.settings import SettingsStore
    done('loading its parts')

    bot.already_running(8765, True)
    done('looking for a copy that is already running')
    claim = instance.claim(folder, 'timing')
    done('the one-copy lock')
    platform = platforms.load(demo=True)
    from fishbot.service import BotService
    store = SettingsStore(Path(folder) / 'settings.json', platform.SYSTEM)
    service = BotService(platform, store)
    done('the pretend game and the fishing service')
    socket.getfqdn('127.0.0.1')
    done("asking the system for this computer's name (the page server does this)")
    server = AppServer(service, 0)
    done('the page')

    server.httpd.server_close()
    service.shutdown()
    if claim is not None:
        claim.release()
    print(json.dumps(steps))


def started(folder):
    return time.perf_counter(), subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--one', str(folder)],
                                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)


def finished(start):
    began, process = start
    said, _ = process.communicate(timeout=600)
    whole = round((time.perf_counter() - began) * 1000)
    return json.loads(said.strip().splitlines()[-1]), whole


def show(title, steps, whole):
    print(title)
    for name, milliseconds in steps:
        print(f'  {milliseconds:7d} ms  {name}')
    inside = sum(milliseconds for _, milliseconds in steps)
    print(f'  {whole - inside:7d} ms  starting Python itself, and closing again')
    print(f'  {whole:7d} ms  in all', flush=True)


def main():
    if sys.argv[1:2] == ['--one']:
        one_start(sys.argv[2])
        return 0

    with tempfile.TemporaryDirectory() as temporary:
        show('One start, the first on this run:', *finished(started(Path(temporary) / 'first')))
        show('One start, again:', *finished(started(Path(temporary) / 'again')))
        both = [started(Path(temporary) / 'a'), started(Path(temporary) / 'b')]
        for number, start in enumerate(both, 1):
            show(f'Two starts at the same moment, number {number}:', *finished(start))
    return 0


if __name__ == '__main__':
    sys.exit(main())
