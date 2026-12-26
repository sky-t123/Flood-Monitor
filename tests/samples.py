"""Sample data for tests that need readings in the database."""

from datetime import UTC, datetime, timedelta

from floodmap.db import repository
from floodmap.usgs.parser import Gauge, Reading

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def store(
    connection, levels, series="series-a", gauge="USGS-1", county=None
) -> None:
    """Store levels given as {minutes before NOW: feet}."""
    with connection:
        repository.save_gauges(
            connection, [Gauge(gauge, "Creek", county, "Stream", 32.0, -86.0)]
        )
        repository.save_readings(
            connection,
            [
                Reading(
                    time_series_id=series,
                    monitoring_location_id=gauge,
                    observed_at=NOW - timedelta(minutes=minutes),
                    level_ft=level,
                    approval_status="Provisional",
                    latitude=None,
                    longitude=None,
                )
                for minutes, level in levels.items()
            ],
        )
