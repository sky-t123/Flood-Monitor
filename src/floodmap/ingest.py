"""Collects readings from USGS and saves them."""

import logging
import sqlite3
from collections.abc import Callable, Collection, Iterator
from datetime import UTC, datetime

from floodmap import config
from floodmap.db import repository
from floodmap.db.repository import SaveCounts
from floodmap.usgs.client import UsgsClient
from floodmap.usgs.errors import UsgsError, UsgsRequestError
from floodmap.usgs.parser import (
    Gauge,
    Reading,
    parse_gauges,
    parse_readings,
)

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def run_import(
    connection: sqlite3.Connection,
    client: UsgsClient,
    clock: Callable[[], datetime] = utc_now,
) -> bool:
    """Import everything new since the last successful run. Safe to repeat.

    Returns False if anything could not be fetched from USGS. Any other error
    is recorded and then raised, since it is likely a bug. Either way, pages
    already saved are kept, and the next run asks for the missing ones again.
    """
    started_at = clock()
    oldest_kept = started_at - config.KEEP_READINGS_FOR
    last_success = repository.last_success_started_at(connection)
    with connection:
        run_id = repository.start_run(connection, started_at)

    added = revised = 0
    gauge_error: UsgsError | None = None
    try:
        for readings in _fetch_batches(client, started_at, last_success):
            recent = [r for r in readings if r.observed_at >= oldest_kept]
            counts, error = _save_batch(connection, client, recent)
            gauge_error = gauge_error or error
            added += counts.added
            revised += counts.revised
        with connection:
            deleted = repository.delete_readings_before(
                connection, oldest_kept
            )
        # Everything else is saved by now. Counting this run as a failure
        # makes the next one ask for the skipped readings again.
        if gauge_error is not None:
            raise gauge_error
    except Exception as error:
        with connection:
            repository.finish_run(
                connection,
                run_id,
                clock(),
                SaveCounts(added, revised),
                error=f"{type(error).__name__}: {error}",
            )
        if isinstance(error, UsgsError):
            logger.error("Import failed: %s", error)
            return False
        raise

    with connection:
        repository.finish_run(
            connection, run_id, clock(), SaveCounts(added, revised)
        )
    logger.info(
        "Import added %d readings, revised %d, and deleted %d old ones",
        added,
        revised,
        deleted,
    )
    return True


def fetch_latest_readings(client: UsgsClient) -> list[Reading]:
    """Fetch and parse the latest reading from every time series."""
    return [
        reading
        for page in client.latest_pages()
        for reading in parse_readings(page)
    ]


def fetch_gauges(
    client: UsgsClient, gauge_ids: Collection[str]
) -> list[Gauge]:
    """Fetch and parse the details of these gauges."""
    return [
        gauge
        for page in client.gauge_pages(gauge_ids)
        for gauge in parse_gauges(page)
    ]


def _fetch_batches(
    client: UsgsClient, now: datetime, last_success: datetime | None
) -> Iterator[list[Reading]]:
    """Yield readings a page at a time, to limit memory use."""
    # This includes gauges that have been quiet for longer than the history
    # period, so the map can show them as having no recent data.
    yield fetch_latest_readings(client)

    # The latest readings alone are not enough. Many gauges send several
    # readings at once, and only the newest of them would appear above.
    changed_since = None
    if last_success is not None:
        changed_since = last_success - config.CHANGES_OVERLAP
    for page in client.history_pages(
        now - config.HISTORY_PERIOD, changed_since
    ):
        yield parse_readings(page)


def _save_batch(
    connection: sqlite3.Connection,
    client: UsgsClient,
    readings: list[Reading],
) -> tuple[SaveCounts, UsgsError | None]:
    """Save readings, and return any gauge lookup error worth retrying."""
    # Finish every request before writing, so the database is never locked
    # while waiting on the network.
    known = repository.known_gauge_ids(connection)
    new_gauges, error = _fetch_new_gauges(client, readings, known)

    known |= {gauge.monitoring_location_id for gauge in new_gauges}
    usable = [r for r in readings if r.monitoring_location_id in known]
    if len(usable) < len(readings):
        logger.warning(
            "Skipped %d readings from gauges with no details",
            len(readings) - len(usable),
        )

    with connection:
        repository.save_gauges(connection, new_gauges)
        return repository.save_readings(connection, usable), error


def _fetch_new_gauges(
    client: UsgsClient, readings: list[Reading], known: set[str]
) -> tuple[list[Gauge], UsgsError | None]:
    new_ids = {r.monitoring_location_id for r in readings} - known
    try:
        return fetch_gauges(client, sorted(new_ids)), None
    except UsgsError as error:
        if not known:
            raise
        # One new gauge should not stop updates for all the others.
        logger.warning("Could not fetch new gauge details: %s", error)
        # A failed request may work next time. Unusable details would not,
        # and retrying them would make every later run count as a failure.
        return [], error if isinstance(error, UsgsRequestError) else None
