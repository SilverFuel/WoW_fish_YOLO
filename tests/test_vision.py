"""Detector and capture tests. They run the real ONNX model on pictures shipped in the repo.

demo_splash.png is a synthetic input optimised to trigger the detector; it is not a game
screenshot. It exists so the confident path can be tested on every system.
"""
import cv2
import numpy as np
import pytest

from fishbot import detector, vision
from fishbot.platforms import demo
from tests.conftest import ROOT

SPLASH_CENTER = (344, 248)  # where the synthetic splash sits in the 640x360 demo frame


@pytest.fixture(scope='module')
def splash_detector():
    return detector.SplashDetector(threads=2)


@pytest.fixture(scope='module')
def calm():
    return cv2.imread(str(demo.ASSETS / 'demo_calm.jpg'))


@pytest.fixture(scope='module')
def splash():
    return cv2.imread(str(demo.ASSETS / 'demo_splash.png'))


class ArrayGrabber:
    """Stands in for the screen: the region is cut out of a picture, optionally at 2x pixel density."""

    def __init__(self, picture, density=1):
        self.picture = picture
        self.density = density
        self.regions = []

    def grab(self, region):
        self.regions.append(region)
        cut = self.picture[region['top']:region['top'] + region['height'],
                           region['left']:region['left'] + region['width']]
        if self.density != 1:
            cut = cv2.resize(cut, None, fx=self.density, fy=self.density, interpolation=cv2.INTER_LINEAR)
        return cut.copy()


@pytest.mark.parametrize('shape, size, expected', [
    ((1080, 1918), 640, (384, 640)),   # the repo's example screenshot
    ((1080, 1920), 640, (384, 640)),
    ((1440, 2560), 640, (384, 640)),
    ((1200, 1920), 640, (416, 640)),   # 16:10
    ((1600, 1200), 640, (640, 480)),   # taller than wide
    ((360, 640), 640, (384, 640)),
    ((810, 1440), 480, (288, 480)),
    ((540, 960), 320, (192, 320)),
])
def test_letterbox_pads_to_the_stride_like_the_original_pipeline(shape, size, expected):
    frame = np.zeros((*shape, 3), dtype=np.uint8)

    tensor, scale, (left, top) = detector.letterbox(frame, size)

    assert tensor.shape == (1, 3, *expected)
    assert tensor.dtype == np.float32
    assert expected[0] % detector.STRIDE == 0 and expected[1] % detector.STRIDE == 0
    assert scale == pytest.approx(min(size / shape[0], size / shape[1]))
    assert 0 <= left < detector.STRIDE and 0 <= top < detector.STRIDE


def test_letterbox_converts_bgr_to_rgb_and_scales_to_0_1():
    frame = np.zeros((384, 640, 3), dtype=np.uint8)
    frame[:, :] = (255, 0, 51)  # blue, green, red

    tensor, scale, padding = detector.letterbox(frame, 640)

    assert scale == 1 and padding == (0, 0)
    assert tensor[0, :, 0, 0].tolist() == pytest.approx([0.2, 0.0, 1.0])


def test_best_detection_maps_the_top_box_back_to_frame_pixels():
    output = np.zeros((1, 5, 3), dtype=np.float32)
    output[0, :, 0] = (100, 100, 20, 20, 0.30)
    output[0, :, 1] = (200, 112, 40, 20, 0.90)
    output[0, :, 2] = (300, 100, 20, 20, 0.60)

    found = detector.best_detection(output, scale=0.5, padding=(0, 12))

    assert found.score == pytest.approx(0.90)
    assert (found.x1, found.y1, found.x2, found.y2) == pytest.approx((360, 180, 440, 220))
    assert found.center == pytest.approx((400, 200))


def test_calm_water_scores_far_below_the_threshold(splash_detector, calm):
    assert splash_detector.detect(calm).score < 0.2


def test_the_shipped_example_screenshot_scores_far_below_the_threshold(splash_detector):
    example = cv2.imread(str(ROOT / 'example.png'))

    assert splash_detector.detect(example).score < 0.2


def test_synthetic_splash_is_found_where_it_was_placed(splash_detector, splash):
    found = splash_detector.detect(splash)

    assert found.score > 0.85
    assert found.center == pytest.approx(SPLASH_CENTER, abs=6)
    assert splash_detector.last_inference_ms > 0


@pytest.mark.parametrize('title_bar', [0, 22, 28, 32, 40])
def test_synthetic_splash_is_still_found_below_a_title_bar(splash_detector, splash, title_bar):
    # On macOS the captured window includes its title bar, whose height differs between systems.
    frame = np.full((360 + title_bar, 640, 3), 235, dtype=np.uint8)
    frame[title_bar:] = splash

    found = splash_detector.detect(frame)

    assert found.score > 0.85
    assert found.center == pytest.approx((SPLASH_CENTER[0], SPLASH_CENTER[1] + title_bar), abs=6)


def test_vision_reports_nothing_on_calm_water(splash_detector, calm):
    watcher = vision.Vision(splash_detector, ArrayGrabber(calm), confidence=0.8, scan_area='full')

    assert watcher.find_splash(dict(demo.REGION)) is None
    assert watcher.last.confident is False


def test_vision_returns_the_screen_position_of_the_splash(splash_detector, splash):
    # The window sits at (300, 200) on the screen; the picture is its contents.
    canvas = np.zeros((560, 940, 3), dtype=np.uint8)
    canvas[200:560, 300:940] = splash
    watcher = vision.Vision(splash_detector, ArrayGrabber(canvas), confidence=0.8, scan_area='full')

    x, y = watcher.find_splash({'left': 300, 'top': 200, 'width': 640, 'height': 360})

    assert (x, y) == pytest.approx((300 + SPLASH_CENTER[0], 200 + SPLASH_CENTER[1]), abs=6)


def test_vision_converts_pixels_to_screen_units_on_a_scaled_display(splash_detector, splash):
    # The grabber returns twice as many pixels as the region asked for, like an unscaled Retina capture.
    watcher = vision.Vision(splash_detector, ArrayGrabber(splash, density=2), confidence=0.8, scan_area='full')

    x, y = watcher.find_splash(dict(demo.REGION))

    assert (x, y) == pytest.approx(SPLASH_CENTER, abs=8)


def test_confidence_setting_decides_what_counts(splash_detector, splash):
    score = splash_detector.detect(splash).score

    strict = vision.Vision(splash_detector, ArrayGrabber(splash), confidence=min(0.999, score + 0.01), scan_area='full')

    assert strict.find_splash(dict(demo.REGION)) is None


@pytest.mark.parametrize('area, fraction', [('full', 1.0), ('center75', 0.75), ('center50', 0.5)])
def test_scan_area_captures_only_the_centre_part(splash_detector, calm, area, fraction):
    grabber = ArrayGrabber(calm)
    watcher = vision.Vision(splash_detector, grabber, confidence=0.8, scan_area=area)

    watcher.find_splash(dict(demo.REGION))

    region = grabber.regions[0]
    assert (region['width'], region['height']) == (round(640 * fraction), round(360 * fraction))
    assert region['left'] == (640 - region['width']) // 2
    assert region['top'] == (360 - region['height']) // 2
    assert watcher.last.frame.shape[:2] == (region['height'], region['width'])


def test_scan_region_keeps_the_window_offset():
    region = vision.scan_region({'left': 100, 'top': 50, 'width': 1920, 'height': 1080}, 0.5)

    assert region == {'left': 580, 'top': 320, 'width': 960, 'height': 540}


def test_survey_looks_at_the_whole_window_and_marks_the_scanned_part(splash_detector, calm):
    watcher = vision.Vision(splash_detector, ArrayGrabber(calm), confidence=0.8, scan_area='center50')

    sighting = watcher.survey(dict(demo.REGION))

    assert sighting.frame.shape[:2] == (360, 640)
    assert sighting.offset == (160, 90)
    assert sighting.scan_size == (320, 180)


def test_preview_is_a_jpeg_no_wider_than_the_preview_width(splash_detector, splash):
    big = cv2.resize(splash, (1920, 1080))
    watcher = vision.Vision(splash_detector, ArrayGrabber(big), confidence=0.8, scan_area='center75')
    sighting = watcher.survey({'left': 0, 'top': 0, 'width': 1920, 'height': 1080})

    data = vision.render_preview(sighting)
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)

    assert data[:2] == b'\xff\xd8'
    assert image.shape[1] == vision.PREVIEW_WIDTH
    assert image.shape[0] == 405


def test_a_confident_sighting_at_the_edge_of_the_window_is_not_accepted(splash_detector, splash):
    # The window is placed so that the splash sits 15 pixels from its left edge.
    canvas = np.zeros((360, 1200, 3), dtype=np.uint8)
    canvas[:, :640] = splash
    window = {'left': SPLASH_CENTER[0] - 15, 'top': 0, 'width': 640, 'height': 360}
    watcher = vision.Vision(splash_detector, ArrayGrabber(canvas), confidence=0.8, scan_area='full')

    assert watcher.find_splash(window) is None
    assert watcher.last.detection.score > 0.8  # the model was sure
    assert watcher.last.confident is False
    assert watcher.last.note == 'too close to the edge of the game window'


def test_take_a_look_judges_a_candidate_the_same_way_a_real_look_does(splash_detector, splash):
    # Green on the page means "it would click this", so the edge and size rules have to apply here too.
    canvas = np.zeros((360, 1200, 3), dtype=np.uint8)
    canvas[:, :640] = splash
    at_the_edge = {'left': SPLASH_CENTER[0] - 15, 'top': 0, 'width': 640, 'height': 360}
    in_the_middle = {'left': 0, 'top': 0, 'width': 640, 'height': 360}
    watcher = vision.Vision(splash_detector, ArrayGrabber(canvas), confidence=0.8, scan_area='full')

    edge = watcher.survey(at_the_edge)
    assert edge.detection.score > 0.8 and edge.confident is False
    assert edge.note == 'too close to the edge of the game window'

    middle = watcher.survey(in_the_middle)
    assert middle.confident is True and middle.note == ''


@pytest.mark.parametrize('position, box, expected', [
    ((960, 540), (80, 60), ''),
    ((100 + 97, 50 + 540), (80, 60), ''),                 # just inside the 5% margin
    ((100 + 60, 50 + 540), (80, 60), 'edge'),             # left edge
    ((100 + 1900, 50 + 540), (80, 60), 'edge'),           # right edge
    ((960, 50 + 20), (80, 60), 'edge'),                   # top edge
    ((960, 50 + 1070), (80, 60), 'edge'),                 # bottom edge
    ((960, 540), (900, 60), 'size'),                      # far too wide
    ((960, 540), (80, 500), 'size'),                      # far too tall
    ((960, 540), (4, 3), 'size'),                         # a speck
])
def test_implausible_judges_position_and_size_against_the_window(position, box, expected):
    window = {'left': 100, 'top': 50, 'width': 1920, 'height': 1080}

    assert expected in vision.implausible(position, box, window)
    assert bool(vision.implausible(position, box, window)) == bool(expected)


def test_black_pictures_are_counted_in_a_row(splash_detector, calm):
    black = ArrayGrabber(np.zeros((360, 640, 3), dtype=np.uint8))
    watcher = vision.Vision(splash_detector, black, confidence=0.8, scan_area='full')

    for _ in range(3):
        watcher.find_splash(dict(demo.REGION))
    assert watcher.blank_streak == 3

    black.picture = calm
    watcher.find_splash(dict(demo.REGION))
    assert watcher.blank_streak == 0


def test_blank_capture_is_recognised():
    assert vision.looks_blank(np.zeros((10, 10, 3), dtype=np.uint8))
    assert not vision.looks_blank(np.full((10, 10, 3), 40, dtype=np.uint8))


# ----- found on the first run against a real game -----

def test_distinct_candidates_come_back_surest_first_without_repeats():
    output = np.zeros((1, 5, 5), dtype=np.float32)
    output[0, :, 0] = (100, 100, 40, 40, 0.95)
    output[0, :, 1] = (102, 101, 40, 40, 0.90)   # the same thing again, slightly shifted
    output[0, :, 2] = (300, 200, 40, 40, 0.85)
    output[0, :, 3] = (500, 100, 40, 40, 0.40)   # below the bar
    output[0, :, 4] = (301, 201, 42, 40, 0.97)

    found = detector.detections(output, scale=1.0, padding=(0, 0), minimum=0.5)

    assert [round(box.score, 2) for box in found] == [0.97, 0.95]
    assert found[0].center == pytest.approx((301, 201)) and found[1].center == pytest.approx((100, 100))


def test_a_surer_candidate_at_the_edge_does_not_hide_a_bite_in_the_middle(splash_detector, calm, splash):
    # Another player's splash at the border, or something drawn over the game there.
    rows = slice(SPLASH_CENTER[1] - 60, SPLASH_CENTER[1] + 60)
    picture = splash.copy()
    picture[rows, 0:100] = splash[rows, SPLASH_CENTER[0] - 20:SPLASH_CENTER[0] + 80]   # a second one, centred 20 px in
    watcher = vision.Vision(splash_detector, ArrayGrabber(picture), confidence=0.8, scan_area='full')

    position = watcher.find_splash(dict(demo.REGION))

    at_the_edge = [box for box in splash_detector.detect_all(picture, minimum=0.8)
                   if box.center[0] < vision.EDGE_MARGIN * 640]
    assert at_the_edge, 'the picture needs a confident candidate at the edge for this to mean anything'
    assert position == pytest.approx(SPLASH_CENTER, abs=8)
    assert watcher.last.confident is True and watcher.last.note == ''


@pytest.mark.parametrize('width, height, area, expected', [
    (1920, 1080, 'full', 640), (2560, 1440, 'full', 640), (1920, 1200, 'full', 640), (1024, 768, 'full', 640),
    (3440, 1440, 'full', 864), (2560, 1080, 'full', 864), (5120, 1440, 'full', 1280),
    (1720, 720, 'center50', 448),
])
def test_a_wide_game_gets_a_wider_input_so_the_bobber_keeps_its_size(splash_detector, width, height, area, expected):
    watcher = vision.Vision(splash_detector, ArrayGrabber(np.zeros((1, 1, 3), np.uint8)), confidence=0.8, scan_area=area)

    assert watcher._input_size(width, height) == expected


def test_the_splash_is_still_found_on_a_very_wide_screen(splash_detector, splash):
    # 32:9. Shrunk to the usual width, the bobber would be half the size the model learnt.
    middle = cv2.resize(splash, (2560, 1440), interpolation=cv2.INTER_CUBIC)
    wide = cv2.copyMakeBorder(middle, 0, 0, 1280, 1280, cv2.BORDER_REPLICATE)
    watcher = vision.Vision(splash_detector, ArrayGrabber(wide), confidence=0.8, scan_area='full')

    position = watcher.find_splash({'left': 0, 'top': 0, 'width': 5120, 'height': 1440})

    assert position == pytest.approx((1280 + SPLASH_CENTER[0] * 4, SPLASH_CENTER[1] * 4), abs=40)


def test_capture_handles_are_let_go_per_thread():
    closed = []

    class Screen:
        def grab(self, region):
            return np.zeros((2, 2, 4), dtype=np.uint8)

        def close(self):
            closed.append(True)

    grabber = vision.ScreenGrabber()
    grabber._local.screen = Screen()
    grabber.grab({'left': 0, 'top': 0, 'width': 2, 'height': 2})

    grabber.close()
    grabber.close()   # nothing left to close; must not fail

    assert closed == [True]


# ----- spotting a bite by movement -----

class LakeGrabber:
    """The simulated lake as the screen. ``clock`` says what time it is in the scene."""

    def __init__(self, lake, clock):
        self.lake, self.clock = lake, clock

    def grab(self, region):
        frame = self.lake.frame(self.clock.now)
        return frame[region['top']:region['top'] + region['height'], region['left']:region['left'] + region['width']].copy()


class SceneClock:
    now = 10.0

    def __call__(self):
        return self.now


def watch_a_cast(watcher, lake, clock, window, spot, bite_after, until=10.0):
    """Cast the way the engine does and look five times a second. Returns (seconds, position) of the bite, or None."""
    for _ in range(3):
        watcher.before_cast(window)
        clock.now += 0.15
    cast_at = clock.now
    lake.cast(cast_at, spot=spot, bite_after=bite_after)
    watcher.cast_started()
    clock.now += 1.0
    while clock.now - cast_at < until:
        position = watcher.find_splash(window)
        if position is not None:
            return clock.now - cast_at, position
        clock.now += 0.2
    return None


def test_by_movement_alone_it_clicks_the_bobber_when_the_fish_bites():
    from tests.lake import Lake

    lake, clock = Lake(seed=11), SceneClock()
    window = {'left': 0, 'top': 0, 'width': 1918, 'height': 1080}
    watcher = vision.Vision(None, LakeGrabber(lake, clock), confidence=0.8, scan_area='full',   # no model is needed
                            spot_bites_by='movement', clock=clock)
    spot = lake.random_spot()

    seconds, position = watch_a_cast(watcher, lake, clock, window, spot, bite_after=5.0)

    assert 5.0 <= seconds <= 5.8
    assert position == pytest.approx(spot, abs=40)        # on the bobber, which is about 100 across
    assert watcher.last.by == 'movement' and watcher.last.confident
    assert watcher.last.movement.bobber is not None
    assert vision.render_preview(watcher.last)[:2] == b'\xff\xd8'


def test_by_movement_it_says_how_close_a_cast_with_no_bite_came():
    from tests.lake import Lake

    lake, clock = Lake(seed=12), SceneClock()
    window = {'left': 0, 'top': 0, 'width': 1918, 'height': 1080}
    watcher = vision.Vision(None, LakeGrabber(lake, clock), confidence=0.8, scan_area='full',
                            spot_bites_by='movement', clock=clock)

    assert watch_a_cast(watcher, lake, clock, window, lake.random_spot(), bite_after=None, until=6.0) is None

    assert watcher.bobber_still_out and not watcher.cast_is_over
    reason = watcher.why_no_bite(None)
    assert reason.startswith('It watched your bobber, and ')
    assert 'pulled in' not in reason


def test_by_movement_a_bobber_that_cannot_be_found_is_said_plainly():
    from tests.lake import Lake

    lake, clock = Lake(seed=12), SceneClock()
    window = {'left': 0, 'top': 0, 'width': 1918, 'height': 1080}
    watcher = vision.Vision(None, LakeGrabber(lake, clock), confidence=0.8, scan_area='full',
                            spot_bites_by='movement', clock=clock)
    for _ in range(3):
        watcher.before_cast(window)
    watcher.cast_started()          # the fishing key did nothing in the game: no bobber ever lands
    for _ in range(40):
        clock.now += 0.2
        assert watcher.find_splash(window) is None

    assert watcher.why_no_bite(None) == 'It could not find your bobber after the cast.'


def test_by_look_alone_nothing_about_movement_is_done(splash_detector, calm):
    watcher = vision.Vision(splash_detector, ArrayGrabber(calm), confidence=0.8, scan_area='full')

    assert watcher.before_cast(dict(demo.REGION)) is None
    watcher.cast_started()
    watcher.find_splash(dict(demo.REGION))

    assert watcher.last.movement is None
    assert not watcher.bobber_still_out and not watcher.cast_is_over
    assert watcher.why_no_bite(0.02) == 'It saw nothing that looked like one.'
    assert watcher.why_no_bite(0.64) == 'The closest thing it saw scored 64%, and it needs 80%.'


def test_both_ways_the_look_still_counts_and_the_reason_names_both(splash_detector):
    game_clock = SceneClock()
    game = demo.DemoGame(bite_after=(1000, 1000), clock=game_clock)
    watcher = vision.Vision(splash_detector, demo.DemoGrabber(game), confidence=0.99, scan_area='full',
                            spot_bites_by='both', clock=game_clock)
    for _ in range(3):
        watcher.before_cast(dict(demo.REGION))
        game_clock.now += 0.15
    game.cast()
    watcher.cast_started()
    best = 0.0
    for _ in range(20):
        game_clock.now += 0.2
        watcher.find_splash(dict(demo.REGION))
        best = max(best, watcher.last.detection.score)

    assert watcher.last.movement is not None and watcher.last.movement.bobber is not None
    assert watcher.why_no_bite(0.64) == ('It watched your bobber, and it never moved like a bite. '
                                         'By its look, the closest thing it saw scored 64%, and it needs 99%.')


# ----- whose bite it is -----
#
# Found by measuring (tools/evaluate.py scenarios --methods both): going both ways, another angler's
# bite was clicked in every cast where it came before ours, because the model's splash counted
# wherever it was.

def cast_beside_another_angler(spot_bites_by, splash_detector, their_bite=3.6, our_bite=6.0, until=9.0):
    """Our cast with somebody else's bobber 420 to the side, which bites first. Returns what each look said."""
    from tests.lake import Lake

    lake, clock = Lake(seed=21), SceneClock()
    window = {'left': 0, 'top': 0, 'width': 1918, 'height': 1080}
    watcher = vision.Vision(splash_detector, LakeGrabber(lake, clock), confidence=0.8, scan_area='full',
                            spot_bites_by=spot_bites_by, clock=clock)
    ours = lake.random_spot()
    theirs = (ours[0] - 420 if ours[0] > 1100 else ours[0] + 420, ours[1] + 40)
    cast_at = clock.now + 3 * 0.15
    lake.other_angler = (*theirs, cast_at - 8.0, cast_at + their_bite)     # their bobber is out before we cast
    for _ in range(3):
        watcher.before_cast(window)
        clock.now += 0.15
    lake.cast(cast_at, spot=ours, bite_after=our_bite)
    watcher.cast_started()
    clock.now += 1.0
    looks = []
    while clock.now - cast_at < until:
        position = watcher.find_splash(window)
        looks.append((round(clock.now - cast_at, 2), position, watcher.last.by, watcher.last.note, watcher.last.detection.score))
        if position is not None:
            break
        clock.now += 0.2
    return ours, theirs, looks


def test_both_ways_another_anglers_bite_is_left_alone_and_ours_is_still_clicked(splash_detector):
    ours, theirs, looks = cast_beside_another_angler('both', splash_detector)

    seconds, position, by, note, score = looks[-1]
    assert position == pytest.approx(ours, abs=40) and 6.0 <= seconds <= 6.8      # the click is on our bobber, at our bite
    assert by in ('look', 'movement') and note == ''
    # Their splash was seen, and was sure enough to click, and was held back for being somewhere else.
    held_back = [look for look in looks[:-1] if look[3] == vision.NOT_OURS]
    assert held_back and all(3.6 <= look[0] <= 5.0 and look[4] >= 0.8 and look[1] is None for look in held_back)


def test_by_look_alone_it_cannot_tell_whose_bite_it_is(splash_detector):
    # Not a wish, a limit: with no bobber watcher there is nothing to say which bobber is ours.
    ours, theirs, looks = cast_beside_another_angler('look', splash_detector)

    seconds, position, by, note, score = looks[-1]
    assert position == pytest.approx(theirs, abs=40) and 3.6 <= seconds <= 4.4 and by == 'look'


def test_both_ways_a_bite_too_early_for_the_watcher_is_still_clicked_by_its_look(splash_detector):
    # Two seconds after the cast the watcher has not yet learnt how the bobber floats, so it cannot call a bite.
    from tests.lake import Lake

    lake, clock = Lake(seed=22), SceneClock()
    window = {'left': 0, 'top': 0, 'width': 1918, 'height': 1080}
    watcher = vision.Vision(splash_detector, LakeGrabber(lake, clock), confidence=0.8, scan_area='full',
                            spot_bites_by='both', clock=clock)
    spot = lake.random_spot()

    seconds, position = watch_a_cast(watcher, lake, clock, window, spot, bite_after=2.0)

    assert 2.0 <= seconds <= 2.8 and position == pytest.approx(spot, abs=40)
    assert watcher.last.by == 'look'


def test_the_square_around_our_bobber_decides_between_two_sure_splashes():
    class Candidate:
        def __init__(self, score, x, y):
            self.score, self.center = score, (x, y)
            self.x1, self.y1, self.x2, self.y2 = x - 30, y - 30, x + 30, y + 30

    watcher = vision.Vision(object(), None, confidence=0.8, scan_area='full')
    region = {'left': 100, 'top': 50, 'width': 1920, 'height': 1080}
    theirs, ours = Candidate(0.95, 400, 600), Candidate(0.85, 1000, 620)
    square = (900, 520, 1100, 720)

    # Without a watched bobber the surest one is taken, as always.
    assert watcher._choose([theirs, ours], (100, 50), (1.0, 1.0), region)[:3] == (theirs, (500, 650), True)
    # With one, the surest splash inside its square is taken, although another is surer.
    assert watcher._choose([theirs, ours], (100, 50), (1.0, 1.0), region, square) == (ours, (1100, 670), True, '')
    # With nothing inside the square, nothing is clicked, and the reason is given.
    assert watcher._choose([theirs], (100, 50), (1.0, 1.0), region, square) == (theirs, (500, 650), False, vision.NOT_OURS)
