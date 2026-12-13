"""The page's "Measure speed": it uses made-up pictures, leaves the game alone, and stays out of the way of fishing."""
import threading

import pytest

import fishbot.service as service_module
from fishbot.platforms import GameWindowNotFound, demo
from tests.test_server import app, call_json  # noqa: F401  (app is a fixture)
from tests.test_service import wait_for


@pytest.fixture
def quick(monkeypatch):
    """A measurement short enough for a test."""
    monkeypatch.setattr(service_module, 'MEASURE_SECONDS', 1)
    monkeypatch.setattr(service_module, 'MEASURE_REPEATS', 3)


def measure(app):
    return app.service.measure_speed(seconds=1, repeats=3)


def test_it_measures_for_the_game_window_and_the_saved_settings(app):
    app.service.store.update({'spot_bites_by': 'movement', 'checks_per_second': 4})
    game = app.service.platform.game
    events = len(game.events)

    measured = measure(app)

    assert measured['ok'] is True
    width, height = demo.REGION['width'], demo.REGION['height']
    assert measured['lines'][0] == f'Measured for your game window as it is now: {width} x {height}.'
    assert f'A game window of {width} x {height}, spotting bites by movement only, 4 looks a second' in measured['lines'][1]
    assert any(line.startswith('One look usually takes') for line in measured['lines'])
    assert any('The model was not needed and was not loaded.' in line for line in measured['lines'])
    assert measured['lines'][-1].startswith('Nothing was captured, pressed or clicked.')
    assert len(game.events) == events                      # the pretend game was sent nothing
    assert app.service.preview_jpeg() is None              # and no picture of it was taken or kept
    assert app.service.snapshot()['state'] == 'idle'


def test_with_the_model_it_says_what_the_model_costs_and_where_it_runs(app):
    measured = measure(app)

    assert measured['ok'] is True
    conditions, stages = measured['result']['conditions'], measured['result']['stages_ms']
    assert conditions['mode'] == 'both' and conditions['capture_processing_measured_with'].startswith("the app's own conversion")
    assert stages['inference']['median'] > 0 and stages['capture_processing']['median'] >= 0
    assert measured['result']['graphics']['providers_in_use'] == ['CPUExecutionProvider']
    assert any('the model runs on CPUExecutionProvider' in line for line in measured['lines'])
    assert app.service._detector is None                   # the measurement's model is not kept afterwards


def test_without_the_game_it_measures_for_a_usual_window_and_says_so(app, monkeypatch):
    def no_game():
        raise GameWindowNotFound('World of Warcraft is not running.')

    monkeypatch.setattr(app.service.platform, 'find_game_window', no_game)
    app.service.store.update({'spot_bites_by': 'movement'})

    measured = measure(app)

    assert measured['ok'] is True
    assert measured['lines'][0].startswith('The game window was not found, so this was measured for a window of 1920 x 1080.')
    assert measured['result']['conditions']['width'] == 1920


def test_it_is_refused_while_fishing(app):
    app.service.store.update({'fishing_key': 'f'})
    assert app.service.start(practice=True) == []
    try:
        measured = measure(app)
    finally:
        app.service.stop()
        app.service.wait(10)

    assert measured['ok'] is False
    assert measured['lines'] == ['Stop it first. Measuring while it fishes would slow the fishing down, and the numbers would be wrong.']


def test_nothing_starts_while_it_measures_and_stop_ends_it(app):
    app.service.store.update({'fishing_key': 'f', 'spot_bites_by': 'movement'})
    done = {}
    thread = threading.Thread(target=lambda: done.update(app.service.measure_speed(seconds=600, repeats=3)), daemon=True)
    thread.start()
    assert wait_for(lambda: app.service._measuring, 10)

    assert app.service.start() == ['It is measuring the speed. Try again when that is done, or press Stop to end it.']
    assert app.service.check_setup() == {'ok': False, 'message': 'It is measuring the speed. Try again when that is done.'}
    assert app.service.measure_speed(seconds=1, repeats=3)['lines'] == ['It is busy with another check. Try again in a moment.']

    app.service.stop()                                      # the Stop button
    thread.join(30)

    assert not thread.is_alive() and done['ok'] is True
    assert done['lines'][0] == 'The measurement was stopped early, so these numbers are rough.'
    assert app.service._measuring is False
    assert app.service.start(practice=True) == []           # and it can be used again straight away
    app.service.stop()
    app.service.wait(10)


def test_a_missing_model_is_said_plainly(app, tmp_path):
    app.service._model_path = tmp_path / 'gone.onnx'

    measured = measure(app)

    assert measured['ok'] is False
    assert measured['lines'] == ['The vision model is missing (gone.onnx). Download the app again, or choose '
                                 '"By movement" under Detection, which does not need it.']
    app.service.store.update({'spot_bites_by': 'movement'})
    assert measure(app)['ok'] is True                       # by movement it does not need the model


def test_a_measurement_that_fails_says_so_and_frees_the_app(app, monkeypatch):
    from fishbot import benchmark

    def broken(*args, **kwargs):
        raise MemoryError('no room')

    monkeypatch.setattr(benchmark, 'run', broken)

    assert measure(app) == {'ok': False, 'lines': ['The speed could not be measured (MemoryError: no room).']}
    assert app.service._measuring is False


def test_the_page_asks_for_it_with_its_token(app, quick):
    app.service.store.update({'spot_bites_by': 'movement'})

    status, reply = call_json(app, 'POST', '/api/benchmark', {})

    assert status == 200 and reply['ok'] is True
    assert set(reply) == {'ok', 'lines'} and reply['lines'][0].startswith('Measured for your game window')
    assert call_json(app, 'POST', '/api/benchmark', {}, token='wrong')[0] == 403
