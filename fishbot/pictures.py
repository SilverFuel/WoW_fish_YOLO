"""Two things done to every picture of the game, kept in one place because they have to be quick.

Measured with ``tools/benchmark.py`` on a 3840 x 2160 picture: turning a capture into a picture
took 41 to 51 ms the old way and about 1 ms this way, with the very same result. Shrinking it to
512 wide took about 17 ms in one go and about 7 ms in two steps.
"""
from __future__ import annotations

import cv2
import numpy as np


def screen_to_bgr(shot):
    """A captured screen (four values per dot: blue, green, red and one unused) as a picture with three.

    The result is exactly what ``np.ascontiguousarray(np.asarray(shot)[:, :, :3])`` gives, only faster.
    """
    return cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2BGR)


def shrink(frame, width):
    """``frame`` made ``width`` dots wide, keeping its shape. Returns (picture, how much smaller it is).

    A picture that is already that narrow comes back as it is, with 1.0. A much wider one is first
    shrunk by a whole number, which OpenCV does quickly, and then the rest of the way. The result
    is close to shrinking in one go but not identical to it: use it for pictures people look at,
    and measure before using it where a decision depends on single dots.
    """
    height, full = frame.shape[:2]
    scale = min(1.0, width / full)
    if scale >= 1.0:
        return frame, 1.0
    target = (width, max(1, round(height * scale)))
    whole = full // width
    if whole >= 2 and height // whole >= 1:
        frame = cv2.resize(frame[:height - height % whole, :full - full % whole], (full // whole, height // whole),
                           interpolation=cv2.INTER_AREA)
    if (frame.shape[1], frame.shape[0]) != target:
        frame = cv2.resize(frame, target, interpolation=cv2.INTER_AREA)
    return frame, scale
