"""The offline speed check. It must measure the app's own code, and never capture, press or click."""
import importlib.util
import json
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from fishbot import benchmark, vision
from tests.conftest import ROOT

SMALL = dict(width=640, height=360, seconds=1, repeats=3)


def load_tool():
    spec = importlib.util.spec_from_file_location('benchmark_tool', ROOT / 'tools' / 'benchmark.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


@pytest.fixture(scope='module')
def by_movement():
    return benchmark.run(mode='movement', **SMALL)


@pytest.fixture(scope='module')
def by_look():
    return benchmark.run(mode='look', **SMALL)


# ----- the arithmetic -----

def test_the_usual_time_and_the_slow_end_are_worked_out_from_the_list():
    spread = benchmark._spread([float(value) for value in range(1, 101)])

    assert spread == {'median': 50.5, 'p95': 95.0, 'max': 100.0, 'n': 100}
    assert benchmark._spread([7.0])['p95'] == 7.0
    assert benchmark._spread([]) is None


def test_steady_growth_is_found_and_a_level_line_is_level():
    leaking = [{'t': float(second), 'memory_bytes': 100_000_000 + second * 1_000_000} for second in range(60)]
    level = [{'t': float(second), 'memory_bytes': 100_000_000 + (second % 2) * 4096} for second in range(60)]

    assert benchmark.growth(leaking) == pytest.approx(60_000_000, rel=0.01)   # a megabyte a second, said per minute
    assert abs(benchmark.growth(level)) < 100_000


def test_too_short_a_run_gives_no_verdict_on_growth():
    assert benchmark.growth([{'t': float(second), 'memory_bytes': second} for second in range(4)]) is None
    assert benchmark.growth([{'t': float(second), 'memory_bytes': None} for second in range(60)]) is None


# ----- the made-up pictures -----

def test_the_pictures_are_the_asked_size_and_as_a_capture_delivers_them():
    pictures = benchmark.make_pictures(800, 450)

    assert len(pictures['calm']) == benchmark.CALM_PICTURES and len(pictures['floating']) == benchmark.FLOATING_PICTURES
    assert all(picture.shape == (450, 800, 4) and picture.dtype == np.uint8 for picture in pictures['calm'] + pictures['floating'])
    assert pictures['bytes'] == 7 * 800 * 450 * 4
    assert 'example.png enlarged to 800 x 450' in pictures['made_from']


def test_no_two_pictures_are_the_same_and_only_the_later_ones_show_a_bobber():
    pictures = benchmark.make_pictures(960, 540)
    calm, floating = pictures['calm'], pictures['floating']

    assert not np.array_equal(calm[0], calm[1]) and not np.array_equal(floating[0], floating[1])
    # Where the bobber is in the real screenshot, at half its size.
    bobber = (slice(303, 345), slice(529, 585))
    water = (slice(400, 440), slice(100, 160))
    difference = np.abs(floating[0].astype(int) - calm[0].astype(int))
    assert difference[bobber].mean() > 3 * difference[water].mean()


def test_the_stand_in_screen_hands_out_the_pictures_in_turn_without_copying_them():
    pictures = [np.full((40, 60, 4), value, dtype=np.uint8) for value in (1, 2, 3)]
    screen = benchmark._Screen(pictures)

    shots = [screen.grab({'left': 10, 'top': 5, 'width': 20, 'height': 8}) for _ in range(4)]

    assert [int(shot[0, 0, 0]) for shot in shots] == [2, 3, 1, 2]
    assert shots[0].shape == (8, 20, 4)
    assert np.shares_memory(shots[0], pictures[1])


# ----- nothing is captured -----

def test_the_apps_own_grabber_is_borrowed_without_ever_opening_the_screen(monkeypatch):
    monkeypatch.setitem(sys.modules, 'mss', None)   # any attempt at a real capture now fails loudly
    screen = benchmark._Screen([np.full((30, 40, 4), 9, dtype=np.uint8)])

    grabber, how = benchmark._grabber(screen)
    frame = grabber.grab({'left': 0, 'top': 0, 'width': 40, 'height': 30})

    assert how.startswith("the app's own conversion")   # the app's code is what gets timed, not a copy of it
    assert frame.shape == (30, 40, 3) and frame.flags['C_CONTIGUOUS'] and int(frame[0, 0, 0]) == 9


def test_a_grabber_that_cannot_be_borrowed_safely_is_not_called_at_all(monkeypatch):
    class OpensTheScreenItself:
        def grab(self, region):
            raise AssertionError('this would have captured the real screen')

    monkeypatch.setattr(vision, 'ScreenGrabber', OpensTheScreenItself)
    monkeypatch.delattr(vision, 'screen_to_bgr', raising=False)
    screen = benchmark._Screen([np.full((30, 40, 4), 9, dtype=np.uint8)])

    grabber, how = benchmark._grabber(screen)

    assert grabber.grab({'left': 0, 'top': 0, 'width': 40, 'height': 30}).shape == (30, 40, 3)
    assert "the tool's copy" in how


def test_a_conversion_the_app_offers_by_name_is_the_one_that_is_measured(monkeypatch):
    used = []

    def screen_to_bgr(shot):
        used.append(shot.shape)
        return np.ascontiguousarray(shot[:, :, :3])

    monkeypatch.setattr(vision, 'screen_to_bgr', screen_to_bgr, raising=False)
    screen = benchmark._Screen([np.full((30, 40, 4), 9, dtype=np.uint8)])

    grabber, how = benchmark._grabber(screen)
    grabber.grab({'left': 0, 'top': 0, 'width': 40, 'height': 30})

    assert used == [(30, 40, 4)] and 'screen_to_bgr' in how


def test_a_run_captures_nothing_and_sends_no_input(monkeypatch):
    monkeypatch.setitem(sys.modules, 'mss', None)
    monkeypatch.setitem(sys.modules, 'pyautogui', None)

    result = benchmark.run(mode='movement', width=480, height=270, seconds=1, repeats=3)

    assert result['look_ms']['n'] == 3


# ----- a run -----

def test_a_run_by_movement_never_loads_the_model(monkeypatch):
    from fishbot import detector

    def no_model(*arguments, **options):
        raise AssertionError('the model must not be loaded to watch for movement')

    monkeypatch.setattr(detector, 'SplashDetector', no_model)

    result = benchmark.run(mode='movement', **SMALL)

    assert result['model']['loaded'] is False and result['model']['ready_ms'] is None
    assert result['stages_ms'].get('inference') is None


def test_a_run_can_be_saved_as_json_and_says_under_which_conditions_it_was_made(by_movement):
    again = json.loads(json.dumps(by_movement))
    conditions = again['conditions']

    assert again['schema'] == benchmark.SCHEMA
    assert (conditions['width'], conditions['height'], conditions['mode']) == (640, 360, 'movement')
    assert conditions['cpu_cores'] >= 1 and conditions['python'] == sys.version.split()[0]
    assert 'example.png' in conditions['pictures']
    assert conditions['capture_processing_measured_with'].startswith("the app's own conversion")
    assert any('Nothing was captured, pressed or clicked' in note for note in again['notes'])


def test_by_movement_the_bobber_is_found_and_then_watched(by_movement):
    stages = by_movement['stages_ms']

    assert stages['movement_phases_seen'].get('watching', 0) >= 3
    assert stages['movement_watching']['median'] > 0 and stages['movement_finding']['median'] > 0
    assert stages['capture_processing']['median'] > 0 and stages['blank_check']['median'] >= 0
    assert stages['recording']['n'] == 3 and stages['preview']['n'] == 3


def test_by_its_look_every_step_of_the_model_is_timed(by_look):
    stages = by_look['stages_ms']

    assert by_look['model']['loaded'] is True and by_look['model']['ready_ms'] > 0
    assert stages['model_input'] == '640 x 384'
    for name in ('preprocessing', 'inference', 'postprocessing'):
        assert stages[name]['n'] == 3 and stages[name]['median'] > 0
    assert stages['inference']['median'] > stages['preprocessing']['median']
    assert 'movement_watching' not in stages
    # One whole look is at least its parts.
    assert by_look['look_ms']['median'] >= stages['inference']['median'] * 0.5


def test_the_graphics_card_report_says_what_could_be_used_and_what_is(by_look):
    graphics = by_look['graphics']

    assert graphics['checked'] is True
    assert 'CPUExecutionProvider' in graphics['available_providers']
    assert graphics['providers_in_use'] == ['CPUExecutionProvider']   # the app asks for the processor, explicitly


def test_the_paced_run_counts_looks_made_late_and_dropped(by_movement):
    paced = by_movement['paced']

    assert paced['requested_looks_per_second'] == 5
    assert paced['looks'] >= 1 and paced['looks_expected'] >= 5
    assert paced['dropped'] == max(0, paced['looks_expected'] - paced['looks'])
    assert 0 <= paced['late'] <= paced['looks']
    assert paced['woke_late_ms'] >= 0 and paced['looks_lost_to_waking_late'] >= 0
    assert paced['look_with_recording_ms']['n'] == paced['looks']
    assert paced['cpu_percent_of_one_core'] >= 0
    assert paced['cpu_percent_of_all_cores'] <= paced['cpu_percent_of_one_core']


def test_memory_is_reported_with_and_without_the_test_pictures(by_movement):
    memory = by_movement['memory']

    assert memory['test_pictures_bytes'] == 7 * 640 * 360 * 4
    if memory['at_end_bytes'] is not None:
        assert memory['without_test_pictures_bytes'] == memory['at_end_bytes'] - memory['test_pictures_bytes']


def test_a_longer_run_samples_memory_processor_and_threads_every_second():
    result = benchmark.run(mode='movement', width=480, height=270, seconds=3.4, repeats=3)
    samples = result['over_time']['samples']

    assert len(samples) >= 2
    assert all(set(sample) == {'t', 'memory_bytes', 'cpu_percent_of_one_core', 'threads'} for sample in samples)
    assert samples[0]['t'] < samples[-1]['t'] <= 4.5
    assert result['over_time']['threads_first'] == samples[0]['threads']
    assert result['over_time']['memory_growth_bytes_per_minute'] is None   # too short to say


def test_a_run_can_be_ended_early():
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 40

    result = benchmark.run(mode='movement', width=480, height=270, seconds=30, repeats=30, stop=stop)

    assert result['stopped_early'] is True
    assert result['paced']['lasted_seconds'] < 5


def test_a_mode_or_size_that_makes_no_sense_is_refused():
    with pytest.raises(ValueError):
        benchmark.run(mode='guess', **SMALL)
    with pytest.raises(ValueError):
        benchmark.run(width=10, height=10)


def test_the_watch_area_is_what_gets_measured():
    whole = benchmark.run(mode='look', scan_area='full', **SMALL)
    middle = benchmark.run(mode='look', scan_area='center50', **SMALL)

    assert whole['stages_ms']['model_input'] == '640 x 384'
    assert middle['stages_ms']['model_input'] == '320 x 192'


# ----- in words -----

def test_the_summary_is_plain_sentences(by_movement, by_look):
    lines = benchmark.summary(by_movement)

    assert lines[0].startswith('A game window of 640 x 360, spotting bites by movement only, 5 looks a second')
    assert any(line.startswith('One look usually takes') for line in lines)
    assert any('The model was not needed and was not loaded' in line for line in lines)
    assert any(line.startswith('Graphics card:') for line in lines)
    assert lines[-1].startswith('Nothing was captured, pressed or clicked')
    assert any('the model runs on CPUExecutionProvider' in line for line in benchmark.summary(by_look))


def test_the_summary_says_so_when_it_cannot_keep_up(by_movement):
    slow = json.loads(json.dumps(by_movement))
    slow['paced'].update(actual_looks_per_second=3.1, looks=31, looks_expected=50, dropped=19, late=31)
    leaking = json.loads(json.dumps(by_movement))
    leaking['over_time']['memory_growth_bytes_per_minute'] = 5 * 1024 * 1024

    assert any('could not keep up with 5 looks a second: it managed 3.1, so 19 of 50 looks were dropped' in line
               for line in benchmark.summary(slow))
    assert any('Memory grew by about 5.0 MB a minute' in line for line in benchmark.summary(leaking))


def test_the_paced_run_measures_how_late_the_computer_wakes_the_program(monkeypatch):
    # Seen on the Mac build machines: a look took 21 ms, and it still made 4 looks a second where 5 were asked
    # for, because every wait lasted longer than was asked. Those looks are the computer's, not the app's.
    really_sleep = time.sleep
    monkeypatch.setattr(benchmark.time, 'sleep', lambda seconds: really_sleep(seconds + 0.05))

    paced = benchmark.run(mode='movement', **dict(SMALL, seconds=3))['paced']

    # At least the 50 ms added here; a machine that wakes programs late by itself adds its own on top.
    assert paced['late'] == 0
    assert paced['woke_late_ms'] >= 45
    assert paced['dropped'] >= 2
    assert paced['dropped'] <= 1 + paced['looks_lost_to_waking_late']


def test_the_summary_tells_looks_that_ran_long_from_waits_that_ran_long(by_movement):
    woken_late = json.loads(json.dumps(by_movement))
    woken_late['paced'].update(actual_looks_per_second=4.07, looks=21, looks_expected=25, dropped=4, late=0,
                               woke_late_ms=46.0, looks_lost_to_waking_late=4.8)
    said = ' '.join(benchmark.summary(woken_late))
    assert 'It made 4.07 looks a second where 5 were asked for, so 4 of 25 looks were dropped.' in said
    assert 'this computer woke the program about 46 ms late' in said and 'could not keep up' not in said

    both = json.loads(json.dumps(by_movement))
    both['paced'].update(actual_looks_per_second=3.1, looks=31, looks_expected=50, dropped=19, late=31,
                         woke_late_ms=20.0, looks_lost_to_waking_late=3.1)
    said = ' '.join(benchmark.summary(both))
    assert 'could not keep up with 5 looks a second' in said
    assert 'About 3 of those went to this computer waking the program late after each wait (about 20 ms each time)' in said

    from_an_older_run = json.loads(json.dumps(by_movement))
    from_an_older_run['paced'].update(actual_looks_per_second=4.0, looks=20, looks_expected=25, dropped=5, late=0)
    for name in ('woke_late_ms', 'looks_lost_to_waking_late'):
        from_an_older_run['paced'].pop(name, None)
    assert 'could not keep up with 5 looks a second' in ' '.join(benchmark.summary(from_an_older_run))


# ----- starting and stopping the pretend game -----

def test_sessions_are_started_and_stopped_in_turn_and_counted():
    before = threading.active_count()

    result = benchmark.service_cycles(cycles=2, mode='movement')

    assert [entry['cycle'] for entry in result['cycles']] == [1, 2]
    assert all(entry['reached_first_cast'] and not entry['still_running'] for entry in result['cycles'])
    assert all(entry['start_to_first_cast_ms'] > 0 and entry['threads'] >= 1 for entry in result['cycles'])
    assert result['conditions']['mode'] == 'movement'
    assert json.loads(json.dumps(result)) == result
    deadline = time.monotonic() + 5
    while threading.active_count() > before and time.monotonic() < deadline:
        time.sleep(0.05)   # the session's own helpers end a moment after it does
    assert threading.active_count() <= before   # nothing is left running
    lines = benchmark.cycles_summary(result)
    assert lines[0] == '2 sessions with the pretend game, one after the other, spotting bites by movement only.'


# ----- the command line -----

def test_the_tool_measures_in_a_process_of_its_own_and_saves_what_it_found(tmp_path):
    saved = tmp_path / 'mine.json'

    done = subprocess.run([sys.executable, str(ROOT / 'tools' / 'benchmark.py'), '--size', '640x360', '--mode', 'movement',
                           '--seconds', '1', '--repeats', '3', '--label', 'mine', '--out', str(saved)],
                          capture_output=True, text=True, timeout=300)

    assert done.returncode == 0, done.stderr
    assert 'A game window of 640 x 360, spotting bites by movement only' in done.stdout
    document = json.loads(saved.read_text(encoding='utf-8'))
    assert document['label'] == 'mine' and len(document['runs']) == 1 and document['cycles'] == []
    assert document['runs'][0]['conditions']['mode'] == 'movement'


def test_another_copy_of_the_project_is_measured_with_the_same_code(tmp_path):
    tool = load_tool()

    result = tool.measure(ROOT, 'run', dict(mode='movement', **SMALL))

    assert 'failed' not in result and result['look_ms']['n'] == 3
    missing = tool.measure(tmp_path, 'run', dict(mode='movement', **SMALL))
    assert 'failed' in missing   # not a copy of the project: said, not raised


def test_two_results_are_put_side_by_side(by_movement, by_look):
    tool = load_tool()
    faster = json.loads(json.dumps(by_movement))
    faster['look_ms']['median'] = by_movement['look_ms']['median'] / 2
    before = {'label': 'before', 'project': {'version': '2.0.0', 'commit': 'abc1234'}, 'made': 'then',
              'runs': [by_movement, by_look], 'cycles': []}
    after = {'label': 'after', 'project': {'version': '2.1.0', 'commit': ''}, 'made': 'now',
             'runs': [faster, by_look, {'failed': 'it broke', 'conditions': {'width': 1}}], 'cycles': []}

    table = '\n'.join(tool.compare(before, after))

    assert '**before** (version 2.0.0, commit abc1234, measured then)' in table
    assert '| 640 x 360 | by movement |' in table and '| 640 x 360 | by its look |' in table
    assert '-50%' in table and '+0%' in table
    assert '### Could not be measured' in table and 'it broke' in table


def test_starting_and_stopping_is_compared_too():
    tool = load_tool()

    def cycles(model_loaded, memory):
        return {'conditions': {'mode': 'movement'}, 'model_loaded': model_loaded,
                'cycles': [{'cycle': number, 'start_to_first_cast_ms': 1500 if number == 1 else 1200,
                            'memory_bytes': memory * 1024 * 1024, 'threads': 9} for number in (1, 2, 3)]}

    before = {'label': 'before', 'runs': [], 'cycles': [cycles(True, 280)]}
    after = {'label': 'after', 'runs': [], 'cycles': [cycles(False, 110)]}

    table = '\n'.join(tool.compare(before, after))

    assert '| by movement | 3 → 3 | yes → no | 1500 → 1500 | 1200 → 1200 | 280 → 110 | 280 → 110 |' in table


def test_a_size_has_to_look_like_a_size():
    done = subprocess.run([sys.executable, str(ROOT / 'tools' / 'benchmark.py'), '--size', 'huge'],
                          capture_output=True, text=True, timeout=60)

    assert done.returncode == 2 and 'Write it like 3840x2160' in done.stderr


def test_what_is_measured_follows_what_was_asked_for():
    tool = load_tool()

    def planned(*arguments, everything=False):
        parser_arguments = ['--looks-per-second', '5', *arguments]
        # The same parsing main() does, without running anything.
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument('--size', action='append', type=tool.a_size)
        parser.add_argument('--mode', action='append')
        parser.add_argument('--scan-area', default='full')
        parser.add_argument('--looks-per-second', type=int, default=5)
        parser.add_argument('--threads', type=int, default=2)
        parser.add_argument('--seconds', type=float)
        parser.add_argument('--repeats', type=int)
        parser.add_argument('--quick', action='store_true')
        parser.add_argument('--sustained', type=float)
        parser.add_argument('--cycles', type=int, default=0)
        return tool.plan(parser.parse_args(parser_arguments), everything=everything)

    assert len(planned()) == len(benchmark.SIZES) * len(benchmark.MODES)
    assert [(kind, options['mode']) for kind, options in planned('--cycles', '3')] == [('cycles', 'both'), ('cycles', 'movement')]
    assert [kind for kind, _ in planned('--cycles', '3', '--mode', 'movement')] == ['cycles']
    assert len(planned('--cycles', '3', everything=True)) == len(benchmark.SIZES) * len(benchmark.MODES) + 2
    quick = planned('--quick')
    assert {(options['width'], options['height']) for _, options in quick} == {(1920, 1080)} and quick[0][1]['seconds'] == 5
    sustained = planned('--sustained', '120', '--size', '3840x2160')
    assert len(sustained) == 1 and sustained[0][1]['seconds'] == 120 and sustained[0][1]['width'] == 3840


def test_several_rounds_give_the_middle_value_and_how_far_apart_they_were(by_movement):
    tool = load_tool()

    def with_look(median):
        run = json.loads(json.dumps(by_movement))
        run['look_ms']['median'] = median
        return run

    before = {'label': 'before', 'runs': [with_look(20.0), with_look(26.0), with_look(21.0)], 'cycles': []}
    after = {'label': 'after', 'runs': [with_look(10.0), with_look(10.5), with_look(13.0)], 'cycles': []}

    table = '\n'.join(tool.compare(before, after))

    assert 'Middle value of 3 runs each.' in table and 'Spread (ms) |' in table
    assert '| 21.0 → 10.5 | -50% |' in table       # the middle run of each, not the best or the worst
    assert '| 6.0 → 3.0 |' in table                 # how far apart the very same code came out


def test_a_note_about_the_conditions_is_written_with_the_table(by_movement, tmp_path, capsys):
    tool = load_tool()
    for name in ('before', 'after'):
        (tmp_path / f'{name}.json').write_text(json.dumps({'label': name, 'runs': [by_movement], 'cycles': []}), encoding='utf-8')
    page = tmp_path / 'table.md'

    code = tool.main(['--compare', str(tmp_path / 'before.json'), str(tmp_path / 'after.json'),
                      '--markdown', str(page), '--note', 'quiet machine,\n game closed'])

    written = page.read_text(encoding='utf-8')
    assert code == 0 and 'Note from whoever measured: quiet machine, game closed' in written   # one line, as given
    assert written.startswith('# Before and after: measured results') and '| 640 x 360 | by movement |' in written
    assert 'Note from whoever measured: quiet machine, game closed' in capsys.readouterr().out
