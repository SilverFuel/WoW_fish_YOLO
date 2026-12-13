"""User settings: defaults, validation, and the JSON file they are saved in.

The file has a version number (``SCHEMA``). An older file is brought up to date when it is read,
after a copy of it has been put aside. Every save keeps the version before it as a backup that can
be restored. A file that cannot be read is never thrown away: it is moved aside and said so.
"""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import sys
import threading
import time
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from urllib.parse import urlparse

from fishbot import keys

APP_NAME = 'wow-fish-yolo'
# The version of the settings file's layout. 1 was a plain list of settings (versions up to 2.0.0).
# 2 wraps them, adds saved profiles, and renames "stop after catches" to "stop after clicks".
SCHEMA = 2

# scan area -> (share of the window that is watched, model input size).
# The input size shrinks with the area, so the bobber keeps the size the model was trained on.
SCAN_AREAS = {'full': (1.0, 640), 'center75': (0.75, 480), 'center50': (0.5, 320)}


@dataclass(frozen=True)
class Settings:
    fishing_key: str = ''
    lure_enabled: bool = False
    lure_key: str = ''
    lure_minutes: int = 10
    pause_hotkey: str = 'f8'
    stop_hotkey: str = 'f9'
    cast_seconds: int = 20
    confidence: float = 0.8
    scan_area: str = 'full'
    spot_bites_by: str = 'both'
    checks_per_second: int = 5
    cpu_threads: int = 2
    stop_after_minutes: int = 0
    stop_after_clicks: int = 0
    stop_after_misses: int = 5
    pause_on_mouse_move: bool = True
    assistant_enabled: bool = False
    assistant_url: str = 'http://localhost:11434/v1'
    assistant_model: str = 'qwen3:8b'
    # The other computer the person has agreed to send questions, settings and activity lines to
    # (its host and port), or '' for none. It only ever counts for the address it was given for.
    assistant_remote_consent: str = ''

    def to_dict(self):
        return asdict(self)


# How a bite is spotted: by the splash's look (the trained model), by the bobber's movement, or by
# either, whichever comes first.
SPOT_BITES_BY = ('both', 'movement', 'look')

SAVE_ATTEMPTS = 6

# Stored as a fraction, typed and shown as a percentage.
SHOWN_AS_PERCENT = {'confidence'}

# field -> (lowest, highest) for the numeric settings
RANGES = {'lure_minutes': (1, 240), 'cast_seconds': (5, 60), 'confidence': (0.5, 0.95),
          'checks_per_second': (1, 15), 'cpu_threads': (1, 8),
          'stop_after_minutes': (0, 1440), 'stop_after_clicks': (0, 10000), 'stop_after_misses': (0, 100)}

LABELS = {'fishing_key': 'Fishing key', 'lure_key': 'Lure key', 'lure_minutes': 'How long a lure lasts',
          'pause_hotkey': 'Pause key', 'stop_hotkey': 'Stop key', 'cast_seconds': 'Wait for a bite',
          'confidence': 'Score needed to count as a bite', 'scan_area': 'How much of the game it watches', 'spot_bites_by': 'How it spots a bite',
          'checks_per_second': 'Looks per second', 'cpu_threads': 'Processor cores it may use',
          'stop_after_minutes': 'Stop after this many minutes', 'stop_after_clicks': 'Stop after this many clicks on the bobber',
          'stop_after_misses': 'Stop after casts in a row with no bite seen',
          'assistant_url': 'Where the assistant runs',
          'assistant_model': 'Which assistant model', 'lure_enabled': 'Use a lure',
          'assistant_enabled': 'Assistant', 'pause_on_mouse_move': 'Let go when I move the mouse',
          'assistant_remote_consent': 'Permission to send to another computer'}

# The assistant's own settings are about where information is sent. They are never part of a saved
# profile, and permission to send to another computer is never taken from an imported file.
ASSISTANT_FIELDS = ('assistant_enabled', 'assistant_url', 'assistant_model', 'assistant_remote_consent')
PROFILE_FIELDS = tuple(field.name for field in fields(Settings) if field.name not in ASSISTANT_FIELDS)
MAX_PROFILES = 20
MAX_PROFILE_NAME = 40

# Names that settings had in older versions of the file.
RENAMED = {'stop_after_catches': 'stop_after_clicks'}


def is_this_computer(url):
    """Whether a web address points at this computer itself (localhost, 127.x.x.x or ::1)."""
    host = (urlparse(url).hostname or '').lower()
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def other_computer(url):
    """The host and port of the other computer a web address points at, or '' if it is this one."""
    if is_this_computer(url):
        return ''
    return (urlparse(url).netloc or '').rsplit('@', 1)[-1].lower()


def _coerce(name, value):
    """Convert one incoming value to the field's type, or raise ValueError with a readable reason."""
    default = getattr(Settings(), name)

    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        raise ValueError('must be on or off')

    if isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError('must be a number')
        try:
            number = float(value)
        except (ValueError, OverflowError):
            raise ValueError('must be a number') from None
        if number != number or number in (float('inf'), float('-inf')):
            raise ValueError('must be a number')
        if isinstance(default, int):
            if number != int(number):
                raise ValueError('must be a whole number')
            number = int(number)
        low, high = RANGES[name]
        if not low <= number <= high:
            if name in SHOWN_AS_PERCENT:
                raise ValueError(f'must be between {round(low * 100)}% and {round(high * 100)}%')
            raise ValueError(f'must be between {low} and {high}')
        return number

    if not isinstance(value, str):
        raise ValueError('must be text')
    return value.strip()


def _check_text(name, value, system):
    if name in ('fishing_key', 'lure_key'):
        value = value.lower()
        if value and value not in keys.pressable_keys(system):
            raise ValueError(f"'{value}' can't be used here. Try a letter or a number")
    elif name in ('pause_hotkey', 'stop_hotkey'):
        value = value.lower()
        if value not in keys.HOTKEYS:
            raise ValueError('must be one of F1 to F12')
    elif name == 'scan_area':
        if value not in SCAN_AREAS:
            raise ValueError('must be full, center75 or center50')
    elif name == 'spot_bites_by':
        if value not in SPOT_BITES_BY:
            raise ValueError('must be both, movement or look')
    elif name == 'assistant_url':
        problem = ValueError('must be a web address such as http://localhost:11434/v1')
        if any(character.isspace() for character in value) or len(value) > 300:
            raise problem
        try:
            parsed = urlparse(value)
            parsed.port  # raises for a port that is not a number
        except ValueError:
            raise problem from None
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            raise problem
        value = value.rstrip('/')
    elif name == 'assistant_model':
        if not value or len(value) > 100:
            raise ValueError('must be a model name such as qwen3:8b')
    elif name == 'assistant_remote_consent':
        value = value.lower()
        if len(value) > 300 or any(character.isspace() for character in value):
            raise ValueError('must be the address of the other computer, or empty')
    return value


def apply_changes(current, changes, system):
    """Apply ``changes`` (a dict of field -> new value) on top of ``current``.

    Returns (settings, errors). A field with an error keeps its current value; unknown fields
    are reported. ``errors`` maps field name to a readable message.
    """
    known = {field.name for field in fields(Settings)}
    values, errors = {}, {}

    for name, raw in changes.items():
        if name not in known:
            errors[name] = 'is not a setting'
            continue
        try:
            value = _coerce(name, raw)
            if isinstance(value, str):
                value = _check_text(name, value, system)
            values[name] = value
        except ValueError as error:
            errors[name] = str(error)

    # Rules that involve more than one field. The field that was just changed takes the blame and
    # is dropped; then the rules are checked again, because dropping one change can expose another
    # clash with a value that is being kept.
    def reject(name, message):
        if name in values:
            errors[name] = message
            values.pop(name)
            return True
        return False

    def drop_one_clash():
        candidate = replace(current, **values)

        if candidate.pause_hotkey == candidate.stop_hotkey:
            return any([reject(name, 'pause and stop need different keys') for name in ('stop_hotkey', 'pause_hotkey')])
        for name in ('fishing_key', 'lure_key'):
            key = getattr(candidate, name)
            for hotkey in ('pause_hotkey', 'stop_hotkey'):
                if key and key == getattr(candidate, hotkey):
                    return (reject(name, f'{key.upper()} is reserved for pausing or stopping the bot')
                            or reject(hotkey, f'{key.upper()} is already the {LABELS[name].lower()}'))
        if candidate.lure_key and candidate.lure_key == candidate.fishing_key:
            return any([reject(name, 'fishing and the lure need different keys') for name in ('lure_key', 'fishing_key')])
        return False

    while drop_one_clash():
        pass

    # Permission to send to another computer belongs to one address. Asked for any other address it
    # is refused; and when the address changes, permission given for the old one no longer counts.
    candidate = replace(current, **values)
    allowed_for = other_computer(candidate.assistant_url)
    if candidate.assistant_remote_consent and candidate.assistant_remote_consent != allowed_for:
        if 'assistant_remote_consent' in values and values['assistant_remote_consent']:
            errors['assistant_remote_consent'] = 'does not match the address the assistant is set to'
        values['assistant_remote_consent'] = ''
        if not current.assistant_remote_consent:
            values.pop('assistant_remote_consent')

    return replace(current, **values), errors


def problems_before_start(settings):
    """Reasons the bot cannot start with these settings, in plain words."""
    problems = []
    if not settings.fishing_key:
        problems.append('Pick your fishing key first.')
    if settings.lure_enabled and not settings.lure_key:
        problems.append('Pick your lure key, or switch the lure off.')
    return problems


def default_folder():
    if sys.platform == 'win32':
        base = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    return base / 'WoWFishYOLO'


def default_path():
    override = os.environ.get('WOW_FISH_YOLO_SETTINGS')
    if override:
        return Path(override)
    return default_folder() / 'settings.json'


def bring_up_to_date(document):
    """Turn what was read from a settings file, of any version this app has written, into
    (settings as a plain dict, profiles as a dict, the version it was in).

    Raises ValueError with a readable reason for something that is not a settings file of ours.
    """
    if not isinstance(document, dict):
        raise ValueError('it is not a settings file')

    if 'schema' not in document and 'settings' not in document:
        version, saved, profiles = 1, document, {}  # version 1: the settings themselves, nothing around them
    else:
        version = document.get('schema')
        if document.get('app', APP_NAME) != APP_NAME:
            raise ValueError('it was made by a different program')
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise ValueError('its version number cannot be read')
        if version > SCHEMA:
            raise ValueError(f'it was made by a newer version of WoW Fish YOLO (settings version {version}; this one reads up to {SCHEMA})')
        saved, profiles = document.get('settings'), document.get('profiles', {})
        if not isinstance(saved, dict):
            raise ValueError('it holds no settings')
        if not isinstance(profiles, dict):
            profiles = {}

    def renamed(values):
        return {RENAMED.get(name, name): value for name, value in values.items()}

    return (renamed(saved),
            {name: renamed(values) for name, values in profiles.items() if isinstance(name, str) and isinstance(values, dict)},
            version)


class SettingsStore:
    """Loads settings from disk and writes them back on every change."""

    def __init__(self, path, system):
        self.path = Path(path)
        self.system = system
        self._lock = threading.Lock()
        self._profiles = {}
        self.notices = []  # things the person should be told about their settings file, in plain words
        self.settings = self._load()

    # ----- reading -----

    @property
    def backup_path(self):
        return self.path.with_name(f'{self.path.stem}.backup.json')

    def _put_aside(self, label):
        """Keep a copy of the settings file as it is now, under a name that says why. Never raises."""
        target = self.path.with_name(f'{self.path.stem}.{label}.json')
        try:
            shutil.copyfile(self.path, target)
            return target
        except OSError:
            return None

    def _load(self):
        try:
            text = self.path.read_text(encoding='utf-8')
        except FileNotFoundError:
            return Settings()
        except (OSError, UnicodeDecodeError) as error:
            self.notices.append(f'Your settings file could not be opened ({getattr(error, "strerror", None) or error}), '
                                'so the usual settings are in use for now.')
            return Settings()

        try:
            saved, profiles, version = bring_up_to_date(json.loads(text))
        except (ValueError, RecursionError) as error:
            why = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else 'it is damaged'
            kept = self._put_aside(f'unreadable-{time.strftime("%Y%m%d-%H%M%S")}')
            self.notices.append(f'Your settings file could not be used ({why}), so the usual settings are in use. '
                                + (f'The old file was kept as {kept.name}.' if kept else 'A copy of the old file could not be kept.'))
            return Settings()

        # A value that no longer validates falls back to its default instead of blocking startup.
        settings, errors = apply_changes(Settings(), saved, self.system)
        dropped = sorted(LABELS.get(name, name) for name in errors if name in LABELS)
        if dropped:
            self.notices.append(f'These saved settings were not valid and went back to their usual values: {", ".join(dropped)}.')
        self._profiles = self._checked_profiles(profiles)

        if version < SCHEMA:
            kept = self._put_aside(f'v{version}.backup')
            self.settings = settings
            try:
                self._save(keep_backup=False)
                self.notices.append(f'Your settings were brought up to date for this version.'
                                    + (f' The file as it was has been kept as {kept.name}.' if kept else ''))
            except OSError:
                pass  # they are still in use for this run, and the next save tries again
        return settings

    def _checked_profiles(self, profiles):
        checked = {}
        for name, values in list(profiles.items())[:MAX_PROFILES]:
            name = name.strip()[:MAX_PROFILE_NAME]
            if not name:
                continue
            settings, _ = apply_changes(Settings(), {field: value for field, value in values.items() if field in PROFILE_FIELDS},
                                        self.system)
            checked[name] = {field: getattr(settings, field) for field in PROFILE_FIELDS}
        return checked

    # ----- changing -----

    def update(self, changes, all_or_nothing=False):
        """Apply and save changes. Raises OSError if the file cannot be written; the new settings
        are still in effect for this run.

        Normally each valid change is applied and the others are reported. With ``all_or_nothing``
        nothing is changed unless every one of them is valid.
        """
        # One change at a time: requests arrive on several threads, and two half-applied
        # updates would lose one of them.
        with self._lock:
            settings, errors = apply_changes(self.settings, changes, self.system)
            if errors and all_or_nothing:
                return self.settings, errors
            if settings != self.settings:
                self.settings = settings
                self._save()
            return settings, errors

    def _document(self):
        return {'app': APP_NAME, 'schema': SCHEMA, 'settings': self.settings.to_dict(), 'profiles': self._profiles}

    def _save(self, keep_backup=True):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if keep_backup and self.path.exists():
            try:
                shutil.copyfile(self.path, self.backup_path)
            except OSError:
                pass  # a backup that cannot be written must not stop the save itself
        temporary = self.path.with_name(f'{self.path.name}.{os.getpid()}.tmp')
        temporary.write_text(json.dumps(self._document(), indent=2), encoding='utf-8')
        for attempt in range(SAVE_ATTEMPTS):
            try:
                temporary.replace(self.path)
                return
            except PermissionError:
                # On Windows a virus scanner or a sync program can hold the file for a moment.
                if attempt == SAVE_ATTEMPTS - 1:
                    raise
                time.sleep(0.05 * (attempt + 1))

    # ----- backup and restore -----

    def has_backup(self):
        return self.backup_path.is_file()

    def restore_backup(self):
        """Go back to the settings as they were before the last save. Returns (settings, problem);
        ``problem`` is '' when it worked. The settings that were replaced become the new backup,
        so restoring twice is back where it started."""
        with self._lock:
            try:
                saved, profiles, _ = bring_up_to_date(json.loads(self.backup_path.read_text(encoding='utf-8')))
            except FileNotFoundError:
                return self.settings, 'There is no earlier version of your settings to go back to.'
            except (OSError, ValueError, RecursionError):
                return self.settings, 'The earlier version of your settings could not be read.'
            settings, _ = apply_changes(Settings(), saved, self.system)
            self.settings, self._profiles = settings, self._checked_profiles(profiles)
            self._save()
            return self.settings, ''

    # ----- taking the settings to another computer -----

    def exported(self):
        """The current settings as a document that ``check_import`` reads back."""
        return {'app': APP_NAME, 'schema': SCHEMA, 'exported': time.strftime('%Y-%m-%d %H:%M:%S'),
                'settings': self.settings.to_dict()}

    def check_import(self, document):
        """Read a settings document without changing anything.

        Returns (changes, errors, problem): the valid settings in it that differ from the current
        ones, what was wrong with the others, and '' or the reason the whole file cannot be used.
        Permission to send to another computer is never taken from a file.
        """
        try:
            saved, _, _ = bring_up_to_date(document)
        except ValueError as error:
            return {}, {}, f'That file cannot be used: {error}.'
        saved.pop('assistant_remote_consent', None)
        settings, errors = apply_changes(self.settings, saved, self.system)
        changes = {name: getattr(settings, name) for name in saved
                   if name not in errors and getattr(settings, name) != getattr(self.settings, name)}
        if settings.assistant_remote_consent != self.settings.assistant_remote_consent:
            changes['assistant_remote_consent'] = settings.assistant_remote_consent  # cleared, because the address changes
        return changes, errors, ''

    # ----- profiles: named sets of settings -----

    def profiles(self):
        with self._lock:
            return sorted(self._profiles, key=str.lower)

    def save_profile(self, name):
        """Keep the current settings under a name. Returns '' or the reason it could not."""
        if not isinstance(name, str) or not name.strip():
            return 'Give the profile a name.'
        name = name.strip()
        if len(name) > MAX_PROFILE_NAME or any(ord(character) < 32 for character in name):
            return f'A profile name can be up to {MAX_PROFILE_NAME} characters.'
        with self._lock:
            if name not in self._profiles and len(self._profiles) >= MAX_PROFILES:
                return f'There is room for {MAX_PROFILES} profiles. Delete one first.'
            self._profiles[name] = {field: getattr(self.settings, field) for field in PROFILE_FIELDS}
            self._save()
        return ''

    def load_profile(self, name):
        """Switch to the settings kept under a name. Returns (settings, errors, problem)."""
        with self._lock:
            values = self._profiles.get(name)
            if values is None:
                return self.settings, {}, 'That profile no longer exists.'
            settings, errors = apply_changes(self.settings, values, self.system)
            if settings != self.settings:
                self.settings = settings
                self._save()
            return settings, errors, ''

    def delete_profile(self, name):
        with self._lock:
            if self._profiles.pop(name, None) is None:
                return 'That profile no longer exists.'
            self._save()
        return ''
