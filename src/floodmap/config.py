"""Project settings, kept in one place so they are easy to tune.

The trend thresholds are this project's own choices. They are not official
flood levels and must not be used to describe a river as flooding.
"""

import os
from datetime import timedelta
from pathlib import Path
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

# USGS Water Data API.
USGS_BASE_URL: Final = "https://api.waterdata.usgs.gov/ogcapi/v1/collections"
USGS_API_KEY_VARIABLE: Final = "USGS_API_KEY"
STATE_NAME: Final = "Alabama"
GAGE_HEIGHT_CODE: Final = "00065"
USGS_PAGE_SIZE: Final = 1000
USGS_HISTORY_PAGE_SIZE: Final = 10_000
USGS_MAX_PAGES: Final = 100

# A pause between pages, to go easy on a free public service.
USGS_PAUSE_SECONDS: Final = 1.0

# Gauge IDs go in the URL, so this keeps it to a safe length.
USGS_GAUGES_PER_REQUEST: Final = 75

# Seconds to wait for a connection, then for each part of the response.
USGS_TIMEOUT_SECONDS: Final = (5, 30)

# Waits of 1, 2, then 4 seconds between the four attempts.
USGS_MAX_ATTEMPTS: Final = 4
USGS_FIRST_RETRY_SECONDS: Final = 1.0

# If USGS asks for a longer wait than this, give up until the next run.
USGS_MAX_RETRY_SECONDS: Final = 60.0

# Log a warning when this few requests are left in the rate limit.
USGS_LOW_REQUESTS_REMAINING: Final = 50

# Collecting and keeping readings.
DATABASE_PATH_VARIABLE: Final = "FLOODMAP_DATABASE"
DEFAULT_DATABASE_PATH: Final = "data/floodmap.db"
COLLECT_EVERY: Final = timedelta(minutes=15)

# How far back each run looks. An empty database gets this much history, and
# an outage up to this long is filled in afterwards.
HISTORY_PERIOD: Final = timedelta(days=7)

# Each run asks for changes since the last successful run began, plus this
# much overlap in case USGS publishes some changes late.
CHANGES_OVERLAP: Final = timedelta(hours=1)

# A gauge with no readings for this long is left off the map.
ACTIVE_WITHIN: Final = timedelta(days=7)

# Older readings are deleted, and are skipped if USGS sends them.
KEEP_READINGS_FOR: Final = timedelta(days=30)

# Website. The data counts as stale after about four missed imports.
UPDATES_STALE_AFTER: Final = timedelta(hours=1)
MAX_READING_HOURS: Final = 168
DEFAULT_RISING_LIMIT: Final = 10
MAX_RISING_LIMIT: Final = 50

# Background map from the USGS National Map. It is in the public domain and
# needs no key. USGS asks for the credit line. Tiles stop at zoom 16.
TILE_URL: Final = (
    "https://basemap.nationalmap.gov/arcgis/rest/services/"
    "USGSTopo/MapServer/tile/{z}/{y}/{x}"
)
TILE_CREDIT: Final = (
    "Map services and data available from U.S. Geological Survey, "
    "National Geospatial Program."
)
TILE_MAX_ZOOM: Final = 16


def database_path() -> Path:
    """Return where the database is, creating its folder if needed."""
    path = Path(
        os.environ.get(DATABASE_PATH_VARIABLE) or DEFAULT_DATABASE_PATH
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
