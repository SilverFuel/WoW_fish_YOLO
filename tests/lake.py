"""The simulated lake lives in ``fishbot/lake.py`` now, so the evaluation tools can use it too.

This keeps the old name working for the tests.
"""
from fishbot.lake import (BOBBER_BOX, HORIZON, LANDS_AFTER_SEC, LINE_END, LINE_TOP, PICTURE,  # noqa: F401
                          SPLASH_LASTS_SEC, Lake)
