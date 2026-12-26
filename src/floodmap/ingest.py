"""Collects readings from USGS and saves them."""

import logging
import sqlite3
from collections.abc import Collection
from datetime import UTC, datetime

from floodmap.db import repository
from floodmap.db.repository import SaveCounts
from floodmap.usgs.client import UsgsClient
from floodmap.usgs.errors import UsgsError
from floodmap.usgs.parser import (
    Gauge,
    Reading,
    parse_gauges,
    parse_readings,
)

logger = logging.getLogger(__name__)


def run_import(connection: sqlite3.Connection, client: UsgsClient) -> bool:
    """Import the latest readings and record the run. Safe to repeat.

    Returns False if USGS could not be used, leaving stored data untouched.
    Any other error is recorded and then raised, since it is likely a bug.
    """
    with connection:
        run_id = repository.start_run(connection, datetime.now(UTC))
    try:
        counts = _import_latest(connection, client)
    except Exception as error:
        with connection:
            repository.finish_run(
                connection,
                run_id,
                datetime.now(UTC),
                error=f"{type(error).__name__}: {error}",
            )
        if isinstance(error, UsgsError):
            logger.error("Import failed: %s", error)
            return False
        raise

    with connection:
        repository.finish_run(connection, run_id, datetime.now(UTC), counts)
    logger.info(
        "Import added %d readings and revised %d",
        counts.added,
        counts.revised,
    )
    return True


def fetch_latest_readings(client: UsgsClient) -> list[Reading]:
    """Fetch and parse the latest reading from every time series."""
    readings = [
        reading
        for page in client.latest_pages()
        for reading in parse_readings(page)
    ]
    logger.info("Fetched %d latest readings", len(readings))
    return readings


def fetch_gauges(
    client: UsgsClient, gauge_ids: Collection[str]
) -> list[Gauge]:
    """Fetch and parse the details of these gauges."""
    return [
        gauge
        for page in client.gauge_pages(gauge_ids)
        for gauge in parse_gauges(page)
    ]


def _import_latest(
    connection: sqlite3.Connection, client: UsgsClient
) -> SaveCounts:
    # Finish every request before writing, so the database is never locked
    # while waiting on the network.
    readings = fetch_latest_readings(client)
    known = repository.known_gauge_ids(connection)
    new_gauges = _fetch_new_gauges(client, readings, known)

    known |= {gauge.monitoring_location_id for gauge in new_gauges}
    usable = [r for r in readings if r.monitoring_location_id in known]
    if len(usable) < len(readings):
        logger.warning(
            "Skipped %d readings from gauges with no details",
            len(readings) - len(usable),
        )

    with connection:
        repository.save_gauges(connection, new_gauges)
        return repository.save_readings(connection, usable)


def _fetch_new_gauges(
    client: UsgsClient, readings: list[Reading], known: set[str]
) -> list[Gauge]:
    new_ids = {r.monitoring_location_id for r in readings} - known
    try:
        return fetch_gauges(client, sorted(new_ids))
    except UsgsError as error:
        if not known:
            raise
        # One new gauge should not stop updates for all the others.
        logger.warning("Could not fetch new gauge details: %s", error)
        return []
