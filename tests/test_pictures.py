"""The two quick picture helpers: they must give what the slower code before them gave."""
import cv2
import numpy as np
import pytest

from fishbot.pictures import screen_to_bgr, shrink


def capture(width, height, seed=1):
    """A made-up screen capture: four values per dot, as the capture library delivers them."""
    return np.random.default_rng(seed).integers(0, 256, (height, width, 4), dtype=np.uint8)


@pytest.mark.parametrize('size', [(1, 1), (37, 23), (640, 360), (1920, 1080)])
def test_a_capture_becomes_exactly_the_picture_it_became_before(size):
    shot = capture(*size)
    before = np.ascontiguousarray(shot[:, :, :3])
    picture = screen_to_bgr(shot)
    assert np.array_equal(picture, before)
    assert picture.dtype == np.uint8 and picture.flags['C_CONTIGUOUS'] and picture.shape == before.shape


def test_the_picture_does_not_share_memory_with_the_capture():
    # The capture library reuses its memory for the next capture, so the picture has to be a copy.
    shot = capture(64, 48)
    picture = screen_to_bgr(shot)
    shot[:] = 0
    assert picture.any()


def test_a_picture_that_is_narrow_enough_is_left_alone():
    frame = capture(400, 225)[:, :, :3].copy()
    same, scale = shrink(frame, 512)
    assert same is frame and scale == 1.0
    assert shrink(frame, 400)[0] is frame


@pytest.mark.parametrize('size', [(1918, 1080), (2560, 1440), (3840, 2160), (7680, 2160), (1300, 7), (513, 300), (1025, 2)])
@pytest.mark.parametrize('width', [400, 512, 720])
def test_a_shrunk_picture_has_the_size_it_always_had(size, width):
    frame = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    small, scale = shrink(frame, width)
    if size[0] <= width:
        assert small is frame and scale == 1.0
        return
    assert scale == pytest.approx(width / size[0])
    assert small.shape == (max(1, round(size[1] * scale)), width, 3)


def test_shrinking_in_two_steps_looks_like_shrinking_in_one():
    # A smooth picture with a sharp-edged "bobber" on it, at the size of a 4K game window.
    height, width = 2160, 3840
    across, down = np.meshgrid(np.linspace(0, 1, width, dtype=np.float32), np.linspace(0, 1, height, dtype=np.float32))
    frame = np.dstack([120 + 80 * across, 90 + 60 * down, 60 + 40 * across * down]).astype(np.uint8)
    cv2.circle(frame, (2100, 1300), 40, (40, 50, 200), -1)
    in_one = cv2.resize(frame, (512, 288), interpolation=cv2.INTER_AREA)
    small, _ = shrink(frame, 512)
    difference = cv2.absdiff(in_one, small)
    assert small.shape == in_one.shape
    assert difference.mean() < 1.0             # of 255
    # The bobber is where it was: its reddest dot has not moved by more than one dot.
    assert np.abs(np.subtract(np.unravel_index(small[:, :, 2].argmax(), small.shape[:2]),
                              np.unravel_index(in_one[:, :, 2].argmax(), in_one.shape[:2]))).max() <= 1


def test_the_picture_given_is_never_drawn_on_or_changed():
    frame = capture(3840, 2160)[:, :, :3].copy()
    before = frame.copy()
    shrink(frame, 720)
    assert np.array_equal(frame, before)
