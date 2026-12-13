"""A report to send when it does not work on someone's computer.

While it fishes, the last couple of casts of the session are kept in memory as small pictures, each
with what the detectors made of it. Nothing is written anywhere until the person asks for a report.

A report is one ZIP. By default it holds text only: the log, the settings, plain facts about the
screens and the game window, and the numbers for each look of the last casts. Pictures of the game
go in only when the person chooses that, because a picture can show more than they mean to share.
Names of the person and their computer are taken out of the text.

Recordings belong to one session. Starting a new session drops what the one before left, so a
report never mixes two sessions, and the person can erase what is kept at any time.
"""
from __future__ import annotations

import collections
import getpass
import io
import json
import platform as host
import re
import sys
import threading
import time
import zipfile
from pathlib import Path

import cv2

from fishbot.pictures import shrink

RECORDED_CASTS = 2
LOOKS_PER_CAST = 180        # the most recent ones are kept, which is where a bite or a miss is decided
RECORDED_WIDTH = 512        # wider than the bobber watcher works at, and close to the detector's own input
RECORD_EVERY_SEC = 0.15     # so that at the usual five looks a second every look is kept, and a cast can be replayed
ALWAYS_RECORD_SCORE = 0.2   # a look this bite-like is kept however soon it comes after the last one
JPEG_QUALITY = 78

# What a report with pictures adds, said to the person before they choose it.
WHAT_PICTURES_SHOW = ('Pictures show your game window as it looked: the water, and anything else that was on screen in '
                      'the game at the time, such as character names or chat if the buttons and bars were not hidden.')


class CastRecorder:
    """Keeps what the bot saw during the last casts of one session. Safe to call from the fishing thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._casts = collections.deque(maxlen=RECORDED_CASTS)
        self.session = ''

    def start_session(self, session):
        """A new session begins: what earlier sessions left is dropped, so they can never be mixed."""
        with self._lock:
            self.session = session
            self._casts.clear()

    def erase(self):
        with self._lock:
            self._casts.clear()

    def look(self, cast, seconds, sighting):
        score = float(sighting.detection.score)
        with self._lock:
            if not self._casts or self._casts[-1]['cast'] != cast:
                self._casts.append({'cast': cast, 'looks': collections.deque(maxlen=LOOKS_PER_CAST)})
            looks = self._casts[-1]['looks']
            # Pictures from before the cast (negative time) are few and all needed to replay it.
            if looks and 0 <= seconds - looks[-1]['seconds'] < RECORD_EVERY_SEC and seconds >= 0 and score < ALWAYS_RECORD_SCORE:
                return

        height, width = sighting.frame.shape[:2]
        frame, scale = shrink(sighting.frame, RECORDED_WIDTH)
        encoded, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not encoded:
            return

        found = sighting.detection
        look = {'seconds': round(float(seconds), 2), 'score': round(score, 4),
                'sure_enough': bool(sighting.confident), 'held_back_because': sighting.note,
                'spotted_by': getattr(sighting, 'by', ''),
                'seen_size': [width, height],
                'box_in_picture': [round(float(value) * scale, 1) for value in (found.x1, found.y1, found.x2, found.y2)],
                'jpeg': jpeg.tobytes()}
        movement = getattr(sighting, 'movement', None)
        if movement is not None:
            look['movement'] = {'phase': movement.phase, 'share_of_a_bite': round(float(movement.strength), 3),
                                'bite': bool(movement.bite), 'bobber_still_there': bool(movement.still_out),
                                'bobber_in_picture': None if movement.bobber is None else
                                [round(float(value) * scale, 1) for value in movement.bobber]}
        with self._lock:
            # Only if this is still the cast it was taken for: the session may have been replaced or erased meanwhile.
            if self._casts and self._casts[-1]['looks'] is looks:
                looks.append(look)

    def casts(self):
        with self._lock:
            return [{'cast': cast['cast'], 'looks': list(cast['looks'])} for cast in self._casts]


def _summary(cast):
    looks = cast['looks']
    if not looks:
        return f'Cast {cast["cast"]}: nothing was recorded.'
    highest = max(looks, key=lambda look: look['score'])
    clicked = [look for look in looks if look['sure_enough']]
    held_back = sorted({look['held_back_because'] for look in looks if look['held_back_because']})
    line = (f'Cast {cast["cast"]}: {len(looks)} looks from {looks[0]["seconds"]} s to {looks[-1]["seconds"]} s '
            f'after casting, each {highest["seen_size"][0]} x {highest["seen_size"][1]} as seen. '
            f'Highest score from the vision model: {round(highest["score"] * 100)}% at {highest["seconds"]} s. ')
    line += (f'A bite was called at {clicked[0]["seconds"]} s (by its {clicked[0].get("spotted_by") or "look"}).'
             if clicked else 'No bite was called.')
    if held_back:
        line += f' Held back because: {"; ".join(held_back)}.'

    watched = [look['movement'] for look in looks if 'movement' in look]
    if watched:
        found_at = next((look['seconds'] for look in looks if look.get('movement', {}).get('bobber_in_picture')), None)
        if found_at is None:
            line += ' By movement: the bobber was never found.'
        else:
            strongest = max(movement['share_of_a_bite'] for movement in watched)
            line += (f' By movement: bobber found at {found_at} s; its strongest movement was {strongest:.2f} times what a bite takes'
                     f'{"; it was pulled in" if any(movement["phase"] == "gone" for movement in watched) else ""}.')
    return line


# ----- keeping names out of the text -----

def _names_to_hide():
    """Pairs of (pattern, what to put in its place) for this computer's person and name."""
    pairs = []
    try:
        home = str(Path.home())
    except (OSError, RuntimeError):
        home = ''
    if len(home) > 3:
        # On Windows the same folder is written with either kind of slash (C:\Users\you and C:/Users/you),
        # depending on which program wrote the line. Both are taken out.
        for spelling in dict.fromkeys((home, home.replace('\\', '/'))):
            pairs.append((re.compile(re.escape(spelling), re.IGNORECASE), '~'))

    names = {}
    computer = host.node()
    if len(computer) >= 3:
        names[computer] = '<computer>'
    users = set()
    try:
        users.add(getpass.getuser())
    except Exception:  # no user name to be had is fine
        pass
    if home:
        users.add(Path(home).name)
    for user in users:
        if len(user) >= 3:
            names[user] = '<user>'
    # Longest first: a computer called JORDAN-PC must go as a whole before "jordan" is looked for,
    # or "-PC" would be left behind.
    for name in sorted(names, key=len, reverse=True):
        pairs.append((re.compile(rf'(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])', re.IGNORECASE), names[name]))
    return pairs


def redact(text, hide=None):
    """Take the person's name, their home folder and the computer's name out of a piece of text."""
    for pattern, replacement in (_names_to_hide() if hide is None else hide):
        text = pattern.sub(lambda match: replacement, text)
    return text


def _shared_settings(settings):
    """The settings as they go into a report: where the assistant runs is said, its address is not."""
    shared = dict(settings)
    if 'assistant_url' in shared:
        from fishbot.settings import is_this_computer
        shared['assistant_url'] = 'this computer' if is_this_computer(shared['assistant_url']) else 'another computer (address left out)'
    if 'assistant_remote_consent' in shared:
        shared['assistant_remote_consent'] = 'given' if shared['assistant_remote_consent'] else 'not given'
    return shared


def text(version, system_facts, settings, state, log, casts, session=''):
    """The words of the report, with names taken out. This is exactly what report.txt holds."""
    lines = ['WoW Fish YOLO report', '',
             f'Made: {time.strftime("%Y-%m-%d %H:%M:%S")}',
             f'Version: {version}',
             f'Python: {sys.version.split()[0]} on {host.system()} {host.release()} ({host.machine()})',
             f'Session: {session or "none yet"}',
             '', '== This computer ==', *system_facts,
             '', '== Settings ==', *(f'{name}: {value}' for name, value in _shared_settings(settings).items()),
             '', '== Right now ==', *(f'{name}: {value}' for name, value in state.items()),
             '', '== The last casts of this session ==', *([_summary(cast) for cast in casts] or ['No cast has been recorded.']),
             '', '== Activity ==',
             *(f'{time.strftime("%H:%M:%S", time.localtime(entry["time"]))} {entry["message"]}' for entry in log)]
    return redact('\n'.join(lines) + '\n')


def pictures_in(casts, clicks, last_picture):
    """How many pictures a report would hold if the person chose to include them, and their size."""
    cast_pictures = [look['jpeg'] for cast in casts for look in cast['looks']]
    total = sum(len(jpeg) for jpeg in cast_pictures) + sum(len(jpeg) for _, jpeg in clicks) + len(last_picture or b'')
    return {'casts': len(cast_pictures), 'clicks': len(clicks), 'last': last_picture is not None, 'bytes': total}


def build(version, system_facts, settings, state, log, casts, clicks, last_picture, session='', include_pictures=False):
    """The report as the bytes of a ZIP file.

    ``clicks`` is a list of (name, jpeg bytes); ``last_picture`` is jpeg bytes or None. Unless
    ``include_pictures`` is set, no picture goes in: only the text, and the numbers for each look.
    """
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('report.txt', text(version, system_facts, settings, state, log, casts, session))
        for cast in casts:
            folder = f'casts/cast-{cast["cast"]:04d}'
            archive.writestr(f'{folder}/looks.json', json.dumps(
                [{name: value for name, value in look.items() if name != 'jpeg'} for look in cast['looks']], indent=1))
            if not include_pictures:
                continue
            for number, look in enumerate(cast['looks']):
                name = f'{number:03d}-at-{look["seconds"]:05.2f}s-{round(look["score"] * 100):02d}pct.jpg'
                archive.writestr(f'{folder}/{name}', look['jpeg'], zipfile.ZIP_STORED)
        if include_pictures:
            for name, jpeg in clicks:
                archive.writestr(f'clicked/{name}.jpg', jpeg, zipfile.ZIP_STORED)
            if last_picture is not None:
                archive.writestr('last-picture.jpg', last_picture, zipfile.ZIP_STORED)
    return data.getvalue()
