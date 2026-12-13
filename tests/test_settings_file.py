"""The settings file itself: its version, bringing an older one up to date, the copy kept before
every save, profiles, and what happens to a file that cannot be used. Nothing is ever thrown away."""
import json

import pytest

from fishbot.settings import (APP_NAME, MAX_PROFILE_NAME, MAX_PROFILES, SCHEMA, Settings, SettingsStore, bring_up_to_date)

# What version 2.0.0 wrote: the settings themselves, nothing around them, and the old name for the click limit.
VERSION_1 = {'fishing_key': 'g', 'lure_enabled': True, 'lure_key': '2', 'lure_minutes': 30, 'pause_hotkey': 'f8',
             'stop_hotkey': 'f9', 'cast_seconds': 25, 'confidence': 0.7, 'scan_area': 'center75', 'spot_bites_by': 'movement',
             'checks_per_second': 5, 'cpu_threads': 2, 'stop_after_minutes': 90, 'stop_after_catches': 40,
             'stop_after_misses': 5, 'pause_on_mouse_move': True, 'assistant_enabled': False,
             'assistant_url': 'http://localhost:11434/v1', 'assistant_model': 'qwen3:8b'}


def written(path):
    return json.loads(path.read_text(encoding='utf-8'))


def names(folder):
    return sorted(entry.name for entry in folder.iterdir())


# ----- the version of the file -----

def test_a_new_file_says_which_app_and_which_version_wrote_it(tmp_path):
    path = tmp_path / 'settings.json'
    SettingsStore(path, 'windows').update({'fishing_key': 'f'})

    document = written(path)

    assert (document['app'], document['schema']) == (APP_NAME, SCHEMA) == ('wow-fish-yolo', 2)
    assert document['settings'] == Settings(fishing_key='f').to_dict() and document['profiles'] == {}


def test_a_file_from_version_2_0_is_brought_up_to_date_and_the_old_one_is_kept(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(VERSION_1), encoding='utf-8')
    as_it_was = path.read_bytes()

    store = SettingsStore(path, 'windows')

    kept = {name: value for name, value in VERSION_1.items() if name != 'stop_after_catches'}
    assert {name: getattr(store.settings, name) for name in kept} == kept     # every choice came across
    assert store.settings.stop_after_clicks == 40                             # under its new, honest name
    assert written(path)['schema'] == SCHEMA and 'stop_after_catches' not in written(path)['settings']
    assert (tmp_path / 'settings.v1.backup.json').read_bytes() == as_it_was   # byte for byte
    assert store.notices == ['Your settings were brought up to date for this version. '
                             'The file as it was has been kept as settings.v1.backup.json.']


def test_bringing_up_to_date_happens_once(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(VERSION_1), encoding='utf-8')
    first = SettingsStore(path, 'windows')
    changed = path.stat().st_mtime_ns

    again = SettingsStore(path, 'windows')

    assert again.settings == first.settings and again.notices == []
    assert path.stat().st_mtime_ns == changed                                 # a current file is not rewritten on reading
    assert names(tmp_path) == ['settings.json', 'settings.v1.backup.json']


def test_a_current_file_is_read_with_its_profiles(tmp_path):
    path = tmp_path / 'settings.json'
    document = {'app': APP_NAME, 'schema': SCHEMA, 'settings': {'fishing_key': 'f', 'cast_seconds': 30},
                'profiles': {'Lake': {'fishing_key': '1', 'cast_seconds': 40}}}
    path.write_text(json.dumps(document), encoding='utf-8')

    store = SettingsStore(path, 'windows')

    assert (store.settings.fishing_key, store.settings.cast_seconds) == ('f', 30)
    assert store.profiles() == ['Lake'] and store.notices == []


@pytest.mark.parametrize('content, why', [
    ('{ not json', 'it is damaged'),
    ('[1, 2, 3]', 'it is not a settings file'),
    (json.dumps({'app': APP_NAME, 'schema': 9, 'settings': {'fishing_key': 'f'}}),
     'it was made by a newer version of WoW Fish YOLO (settings version 9; this one reads up to 2)'),
    (json.dumps({'app': 'another-program', 'schema': 2, 'settings': {}}), 'it was made by a different program'),
    (json.dumps({'app': APP_NAME, 'schema': 'two', 'settings': {}}), 'its version number cannot be read'),
    (json.dumps({'app': APP_NAME, 'schema': True, 'settings': {}}), 'its version number cannot be read'),
    (json.dumps({'app': APP_NAME, 'schema': 2, 'settings': 'none'}), 'it holds no settings'),
])
def test_a_file_that_cannot_be_used_is_put_aside_never_thrown_away(tmp_path, content, why):
    path = tmp_path / 'settings.json'
    path.write_text(content, encoding='utf-8')

    store = SettingsStore(path, 'windows')

    assert store.settings == Settings()                                       # the usual settings, so the app still starts
    aside = [name for name in names(tmp_path) if name.startswith('settings.unreadable-')]
    assert len(aside) == 1 and (tmp_path / aside[0]).read_text(encoding='utf-8') == content
    assert store.notices == [f'Your settings file could not be used ({why}), so the usual settings are in use. '
                             f'The old file was kept as {aside[0]}.']

    store.update({'fishing_key': 'f'})                                        # and saving works again from here

    assert SettingsStore(path, 'windows').settings.fishing_key == 'f'
    assert (tmp_path / aside[0]).read_text(encoding='utf-8') == content


def test_a_file_that_cannot_be_opened_is_said_and_left_alone(tmp_path):
    path = tmp_path / 'settings.json'
    path.mkdir()                                                              # something is in the way that is not a file

    store = SettingsStore(path, 'windows')

    assert store.settings == Settings()
    assert len(store.notices) == 1 and store.notices[0].startswith('Your settings file could not be opened (')
    assert store.notices[0].endswith('so the usual settings are in use for now.')
    assert path.is_dir()


def test_saved_values_that_are_no_longer_valid_go_back_to_the_usual_ones_and_are_named(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'app': APP_NAME, 'schema': SCHEMA,
                                'settings': {'fishing_key': 'f', 'cast_seconds': 9999, 'confidence': 'high', 'left_over': 1}}),
                    encoding='utf-8')

    store = SettingsStore(path, 'windows')

    assert (store.settings.fishing_key, store.settings.cast_seconds, store.settings.confidence) == ('f', 20, 0.8)
    assert store.notices == ['These saved settings were not valid and went back to their usual values: '
                             'Score needed to count as a bite, Wait for a bite.']


def test_a_very_deeply_nested_file_is_treated_as_damaged_not_as_a_crash(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text('[' * 100000 + ']' * 100000, encoding='utf-8')

    store = SettingsStore(path, 'windows')

    assert store.settings == Settings() and 'could not be used' in store.notices[0]


@pytest.mark.parametrize('document, version', [(VERSION_1, 1), ({'schema': 1, 'settings': VERSION_1}, 1),
                                               ({'app': APP_NAME, 'schema': 2, 'settings': {'stop_after_clicks': 3}}, 2)])
def test_every_version_this_app_has_written_can_be_read(document, version):
    saved, profiles, found = bring_up_to_date(document)

    assert found == version and profiles == {}
    assert 'stop_after_catches' not in saved and saved['stop_after_clicks'] in (40, 3)


def test_old_names_are_renamed_inside_profiles_too():
    saved, profiles, _ = bring_up_to_date({'schema': 1, 'settings': {}, 'profiles': {'Old': {'stop_after_catches': 7}, 5: {}, 'Bad': 'x'}})

    assert profiles == {'Old': {'stop_after_clicks': 7}}


# ----- the copy from before the last save -----

def test_every_save_keeps_the_settings_from_before_it(tmp_path):
    path = tmp_path / 'settings.json'
    store = SettingsStore(path, 'windows')
    assert store.has_backup() is False

    store.update({'cast_seconds': 30})
    assert store.has_backup() is False                                        # the first save had nothing before it
    store.update({'cast_seconds': 45})

    assert store.has_backup() is True
    assert written(store.backup_path)['settings']['cast_seconds'] == 30
    assert written(path)['settings']['cast_seconds'] == 45


def test_going_back_restores_the_settings_and_going_back_again_undoes_that(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')
    store.update({'cast_seconds': 30, 'fishing_key': 'f'})
    store.update({'cast_seconds': 45, 'fishing_key': 'g'})

    settings, problem = store.restore_backup()

    assert problem == '' and (settings.cast_seconds, settings.fishing_key) == (30, 'f')
    assert SettingsStore(tmp_path / 'settings.json', 'windows').settings == settings   # it is what is on disk too
    settings, problem = store.restore_backup()
    assert problem == '' and (settings.cast_seconds, settings.fishing_key) == (45, 'g')


def test_going_back_brings_the_profiles_from_then_back_as_well(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')
    store.update({'cast_seconds': 30})
    assert store.save_profile('Lake') == ''
    assert store.delete_profile('Lake') == ''                                 # the save before this one still had it

    _, problem = store.restore_backup()

    assert problem == '' and store.profiles() == ['Lake']


def test_going_back_with_nothing_to_go_back_to_changes_nothing(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')
    store.update({'cast_seconds': 30})

    assert store.restore_backup() == (store.settings, 'There is no earlier version of your settings to go back to.')

    store.update({'cast_seconds': 45})
    store.backup_path.write_text('{ damaged', encoding='utf-8')

    assert store.restore_backup() == (store.settings, 'The earlier version of your settings could not be read.')
    assert store.settings.cast_seconds == 45


def test_a_copy_that_cannot_be_written_does_not_stop_the_save(tmp_path):
    path = tmp_path / 'settings.json'
    store = SettingsStore(path, 'windows')
    store.update({'cast_seconds': 30})
    store.backup_path.mkdir()                                                 # the copy cannot be written here

    store.update({'cast_seconds': 45})

    assert written(path)['settings']['cast_seconds'] == 45


# ----- profiles -----

def test_a_profile_keeps_a_whole_set_of_settings_under_a_name(tmp_path):
    path = tmp_path / 'settings.json'
    store = SettingsStore(path, 'windows')
    store.update({'fishing_key': 'f', 'cast_seconds': 30, 'spot_bites_by': 'movement'})
    assert store.save_profile('  Classic lake  ') == ''
    store.update({'fishing_key': 'g', 'cast_seconds': 15, 'spot_bites_by': 'look'})

    settings, errors, problem = store.load_profile('Classic lake')

    assert (errors, problem) == ({}, '')
    assert (settings.fishing_key, settings.cast_seconds, settings.spot_bites_by) == ('f', 30, 'movement')
    assert SettingsStore(path, 'windows').profiles() == ['Classic lake']      # profiles are kept between runs


def test_a_profile_never_carries_the_assistant_or_its_permission(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')
    store.update({'assistant_enabled': True, 'assistant_url': 'http://192.168.1.20:11434/v1'})
    store.update({'assistant_remote_consent': '192.168.1.20:11434'})
    assert store.settings.assistant_remote_consent == '192.168.1.20:11434'
    store.save_profile('Here')
    store.update({'assistant_enabled': False, 'assistant_url': 'http://localhost:11434/v1'})
    assert store.settings.assistant_remote_consent == ''                      # the address changed, so the permission is gone

    settings, _, _ = store.load_profile('Here')

    assert settings.assistant_enabled is False and settings.assistant_url == 'http://localhost:11434/v1'
    assert settings.assistant_remote_consent == ''
    assert not any(name.startswith('assistant') for name in written(tmp_path / 'settings.json')['profiles']['Here'])


def test_profile_names_are_checked_and_their_number_is_limited(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')

    assert store.save_profile('') == store.save_profile('   ') == store.save_profile(None) == 'Give the profile a name.'
    assert store.save_profile('x' * (MAX_PROFILE_NAME + 1)) == f'A profile name can be up to {MAX_PROFILE_NAME} characters.'
    assert store.save_profile('two\nlines') == f'A profile name can be up to {MAX_PROFILE_NAME} characters.'
    for number in range(MAX_PROFILES):
        assert store.save_profile(f'Profile {number:02}') == ''
    assert store.save_profile('One too many') == f'There is room for {MAX_PROFILES} profiles. Delete one first.'
    assert store.save_profile('Profile 00') == ''                             # saving over an existing one is always allowed
    assert store.delete_profile('Profile 00') == '' and store.save_profile('One too many') == ''


def test_a_profile_that_is_gone_is_said_plainly(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')

    assert store.load_profile('Nothing') == (store.settings, {}, 'That profile no longer exists.')
    assert store.delete_profile('Nothing') == 'That profile no longer exists.'


def test_profiles_in_a_file_are_checked_like_everything_else(tmp_path):
    path = tmp_path / 'settings.json'
    profiles = {f'P{number}': {'cast_seconds': 30} for number in range(MAX_PROFILES + 5)}
    profiles.update({'  ': {'cast_seconds': 30}})
    document = {'app': APP_NAME, 'schema': SCHEMA, 'settings': {},
                'profiles': {'Odd': {'cast_seconds': 9999, 'fishing_key': 'f', 'assistant_remote_consent': 'far:1', 'left_over': 1}, **profiles}}
    path.write_text(json.dumps(document), encoding='utf-8')

    store = SettingsStore(path, 'windows')

    assert len(store.profiles()) == MAX_PROFILES and 'Odd' in store.profiles()
    settings, errors, problem = store.load_profile('Odd')
    assert (errors, problem) == ({}, '')
    assert (settings.fishing_key, settings.cast_seconds, settings.assistant_remote_consent) == ('f', 20, '')


# ----- taking the settings to another computer -----

def test_what_is_exported_can_be_read_back_and_changes_nothing_until_it_is_applied(tmp_path):
    first = SettingsStore(tmp_path / 'a' / 'settings.json', 'windows')
    first.update({'fishing_key': 'f', 'cast_seconds': 30, 'stop_after_minutes': 60})
    exported = json.loads(json.dumps(first.exported()))
    second = SettingsStore(tmp_path / 'b' / 'settings.json', 'windows')

    changes, errors, problem = second.check_import(exported)

    assert (errors, problem) == ({}, '')
    assert changes == {'fishing_key': 'f', 'cast_seconds': 30, 'stop_after_minutes': 60}
    assert second.settings == Settings()                                      # looking at a file applies nothing
    second.update(changes)
    assert second.settings == first.settings


def test_an_export_holds_no_profiles_and_no_names(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json', 'windows')
    store.save_profile('Mine')

    exported = store.exported()

    assert set(exported) == {'app', 'schema', 'exported', 'settings'}
    assert str(tmp_path) not in json.dumps(exported)
