"""Settings for the trend rule, kept in one place so they are easy to tune.

These thresholds are this project's own choices. They are not official flood
levels and must not be used to describe a river as flooding.
"""

from datetime import timedelta
from typing import Final

# Changes in water level, in feet, over TREND_LOOKBACK.
RISING_QUICKLY_FEET: Final = 1.0
RISING_FEET: Final = 0.1
FALLING_FEET: Final = -0.1

# The latest reading is compared with the one closest to this much earlier.
TREND_LOOKBACK: Final = timedelta(hours=3)

# How far from the lookback time an earlier reading may be and still count.
# Without this limit, a gap in the data could turn a 10-hour change into a
# "3-hour" one.
TREND_LOOKBACK_TOLERANCE: Final = timedelta(minutes=30)

# A gauge whose latest reading is older than this has no recent data.
STALE_AFTER: Final = timedelta(hours=3)
