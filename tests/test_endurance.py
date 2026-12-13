"""Does anything pile up? Sessions started and stopped over and over, and a longer run watched
for growing memory and extra threads. Everything runs against the pretend game and made-up pictures."""
import gc
import threading
import time

import pytest

from fishbot import benchmark, resources
from fishbot.service import BotService
from fishbot.settings import SettingsStore
from tests.test_service import DemoPlatform, wait_for

MEBIBYTE = 1024 * 1024


@pytest.fixture
def service(tmp_path):
    platform = DemoPlatform()
    service = BotService(platform, SettingsStore(tmp_path / 'settings.json', platform.SYSTEM))
    service.store.update({'fishing_key': 'f', 'checks_per_second': 15})
    yield service
    service.shutdown()


def settled_threads(at_most, seconds=5.0):
    """The number of threads once the helpers of a finished session have ended."""
    deadline = time.monotonic() + seconds
    while threading.active_count() > at_most and time.monotonic() < deadline:
        time.sleep(0.05)
    return threading.active_count()


def one_session(service, **how):
    presses = sum(1 for event in service.platform.game.events if event[0] == 'press')
    assert service.start(**how) == []
    if not how.get('practice'):
        assert wait_for(lambda: sum(1 for event in service.platform.game.events if event[0] == 'press') > presses, 30)
    else:
        assert wait_for(lambda: service.snapshot()['state'] == 'practice', 30)
    service.stop()
    service.wait(15)
    assert service.running is False


@pytest.mark.parametrize('mode', ['movement', 'both'])
def test_starting_and_stopping_over_and_over_leaves_nothing_behind(service, mode):
    service.store.update({'spot_bites_by': mode})
    threads_before = threading.active_count()
    memory = []

    for number in range(12):
        one_session(service)
        gc.collect()
        memory.append(resources.memory_bytes())
        assert (service._detector is None) == (mode == 'movement')     # kept only where a session uses it
        assert service._vision is None and service._bot is None
        assert settled_threads(threads_before) <= threads_before, f'a thread was left running after session {number + 1}'

    # The first sessions pay for loading things once. From the third on, memory has to stay level.
    if None not in memory:
        assert memory[-1] - memory[2] < 40 * MEBIBYTE, [round(value / MEBIBYTE) for value in memory]
    assert service.snapshot()['state'] == 'idle'
    one_session(service)                                    # and it still works


def test_every_kind_of_session_can_follow_every_other(service):
    threads_before = threading.active_count()

    for how in ({}, {'practice': True}, {'test': True}, {'practice': True}, {}, {'test': True}, {}):
        if how.get('test'):
            assert service.start(test=True) == []
            assert wait_for(lambda: not service.running, 60)
            service.wait(5)
        else:
            one_session(service, **how)
        service.check_setup()                               # a check of the game in between, as a person would

    assert settled_threads(threads_before) <= threads_before
    assert service.running is False


def test_stop_pressed_many_times_and_at_odd_moments_never_breaks_it(service):
    for _ in range(5):
        service.stop()                                      # with nothing running
    for delay in (0.0, 0.01, 0.05, 0.2):
        assert service.start() == []
        time.sleep(delay)
        for _ in range(3):
            service.stop()
        service.wait(15)
        assert service.running is False
    one_session(service)


def test_a_longer_run_keeps_its_memory_and_its_threads_level():
    """Thirty seconds of looking at 5 looks a second, by movement, on made-up pictures of a 1280 x 720 window."""
    threads_of_its_own = threading.active_count()
    result = benchmark.run(1280, 720, mode='movement', seconds=30, repeats=3)

    over_time = result['over_time']
    assert len(over_time['samples']) >= 20
    # The threads this program starts itself: no more after than before.
    assert threading.active_count() <= threads_of_its_own
    # The system's count also holds threads that Windows and the libraries start and end as they please
    # (on Windows one of them ended during this run), so it may fall and may differ by one. It may not climb.
    assert over_time['threads_last'] <= over_time['threads_first'] + 1
    growth = over_time['memory_growth_bytes_per_minute']
    assert growth is not None and growth < 5 * MEBIBYTE, f'memory grew by {growth / MEBIBYTE:.1f} MB a minute'
    # Its own pace: no look ran over its time, and no looks went missing but the ones the computer itself
    # took, by waking the program late after a wait. (The Mac build machines do that: a look of 21 ms there,
    # and still 4 looks a second where 5 were asked for.)
    paced = result['paced']
    assert paced['late'] <= 2, paced
    assert paced['dropped'] <= 2 + paced['looks_lost_to_waking_late'], paced


def test_the_pictures_kept_for_a_report_have_an_upper_limit(service):
    """However long it fishes, only the last casts and the last few clicks are kept."""
    from fishbot import report
    from fishbot.service import CLICKS_KEPT

    service.store.update({'spot_bites_by': 'look', 'cast_seconds': 5})
    assert service.start() == []
    assert wait_for(lambda: service.snapshot()['stats']['casts'] >= report.RECORDED_CASTS + 2, 120)
    service.stop()
    service.wait(15)

    casts = service._recorder.casts()
    assert len(casts) <= report.RECORDED_CASTS
    assert all(len(cast['looks']) <= report.LOOKS_PER_CAST for cast in casts)
    assert len(service.snapshot()['clicks']) <= CLICKS_KEPT
    assert len(service.snapshot()['log']) <= 300
