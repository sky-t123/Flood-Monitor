"""Collects readings from USGS. Saving them comes in the next milestone."""

import logging

from floodmap.usgs.client import UsgsClient
from floodmap.usgs.parser import Reading, parse_readings

logger = logging.getLogger(__name__)


def fetch_latest_readings(client: UsgsClient) -> list[Reading]:
    """Fetch and parse the latest reading from every time series."""
    readings = [
        reading
        for page in client.latest_pages()
        for reading in parse_readings(page)
    ]
    logger.info("Fetched %d latest readings", len(readings))
    return readings
