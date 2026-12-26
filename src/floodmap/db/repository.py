"""Every SQL query in the project.

These functions do not commit. The caller decides which changes belong
together by wrapping them in `with connection:`, which commits them all or,
if something fails, none of them.
"""

import sqlite3
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from floodmap import config
from floodmap.usgs.parser import Gauge, Reading


SETUP_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True, slots=True)
class SaveCounts:
    """How many readings were new, and how many USGS had revised."""

    added: int
    revised: int


@dataclass(frozen=True, slots=True)
class GaugeLevel:
    """A gauge's latest water level and how much it has changed."""

    gauge_id: str
    name: str
    county: str | None
    site_type: str
    latitude: float
    longitude: float
    time_series_id: str
    latest_at: datetime | None  # None if no stored reading has a value.
    latest_ft: float | None
    earlier_at: datetime | None  # None if nothing is close to 3 hours before.
    change_ft: float | None


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the database, creating the file and tables if needed."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    # SQLite ignores foreign keys unless each connection turns them on.
    connection.execute("PRAGMA foreign_keys = ON")
    _set_up(connection)
    return connection


def _set_up(connection: sqlite3.Connection) -> None:
    schema = resources.files("floodmap.db").joinpath("schema.sql")
    script = schema.read_text(encoding="utf-8")
    give_up_at = time.monotonic() + SETUP_TIMEOUT_SECONDS
    while True:
        try:
            # WAL lets the website read while the collector is writing.
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(script)
            return
        except sqlite3.OperationalError as error:
            # The website and collector may both be creating the database.
            # SQLite does not always wait its turn when turning on WAL, so
            # do the waiting here. Every step is safe to repeat.
            is_busy = error.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
            if not is_busy or time.monotonic() > give_up_at:
                raise
            time.sleep(0.05)


def connect_read_only(path: Path | str) -> sqlite3.Connection:
    """Open an existing database for reading. Any write is an error."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def known_gauge_ids(connection: sqlite3.Connection) -> set[str]:
    return {row["id"] for row in connection.execute("SELECT id FROM gauges")}


def save_gauges(
    connection: sqlite3.Connection, gauges: Sequence[Gauge]
) -> None:
    """Add gauges, or update the details of ones already stored."""
    connection.executemany(
        """
        INSERT INTO gauges (id, name, county, site_type, latitude, longitude)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (id) DO UPDATE SET
            name = excluded.name,
            county = excluded.county,
            site_type = excluded.site_type,
            latitude = excluded.latitude,
            longitude = excluded.longitude
        """,
        [
            (
                gauge.monitoring_location_id,
                gauge.name,
                gauge.county,
                gauge.site_type,
                gauge.latitude,
                gauge.longitude,
            )
            for gauge in gauges
        ],
    )


def save_readings(
    connection: sqlite3.Connection, readings: Sequence[Reading]
) -> SaveCounts:
    """Add new readings and update revised ones. Their gauges must exist."""
    connection.executemany(
        """
        INSERT INTO time_series (id, gauge_id) VALUES (?, ?)
        ON CONFLICT (id) DO NOTHING
        """,
        {(r.time_series_id, r.monitoring_location_id) for r in readings},
    )
    rows = [
        {
            "series": reading.time_series_id,
            "observed_at": to_timestamp(reading.observed_at),
            "level": reading.level_ft,
            "status": reading.approval_status,
        }
        for reading in readings
    ]
    # Two steps instead of one upsert, so new and revised rows can be
    # counted separately.
    added = connection.executemany(
        """
        INSERT INTO readings
            (time_series_id, observed_at, level_ft, approval_status)
        VALUES (:series, :observed_at, :level, :status)
        ON CONFLICT (time_series_id, observed_at) DO NOTHING
        """,
        rows,
    ).rowcount
    # IS NOT works like != but also handles NULL, so a value that goes
    # missing or is filled in later counts as a change.
    revised = connection.executemany(
        """
        UPDATE readings
        SET level_ft = :level, approval_status = :status
        WHERE time_series_id = :series
          AND observed_at = :observed_at
          AND (level_ft IS NOT :level OR approval_status IS NOT :status)
        """,
        rows,
    ).rowcount
    # rowcount is -1 when there was nothing to run.
    return SaveCounts(added=max(added, 0), revised=max(revised, 0))


def gauge_levels(
    connection: sqlite3.Connection, now: datetime
) -> list[GaugeLevel]:
    """Return the level and recent change for each active gauge."""
    rows = connection.execute(
        """
        -- The newest reading with a value, for each recently active series.
        WITH latest AS (
            SELECT
                time_series.id AS series_id,
                time_series.gauge_id,
                (
                    SELECT observed_at FROM readings
                    WHERE time_series_id = time_series.id
                      AND level_ft IS NOT NULL
                    ORDER BY observed_at DESC
                    LIMIT 1
                ) AS latest_at
            FROM time_series
            WHERE EXISTS (
                SELECT 1 FROM readings
                WHERE time_series_id = time_series.id
                  AND observed_at >= :active_since
            )
        ),
        -- One series per gauge. Prefer a working sensor, then use the ID so
        -- the choice does not switch back and forth between runs.
        ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY gauge_id
                ORDER BY
                    latest_at >= :fresh_since DESC,
                    latest_at IS NULL,
                    series_id
            ) AS choice
            FROM latest
        ),
        chosen AS (
            SELECT * FROM ranked WHERE choice = 1
        ),
        -- Readings near the lookback time, ranked by how close they are.
        candidates AS (
            SELECT
                series_id,
                observed_at,
                level_ft,
                ROW_NUMBER() OVER (
                    PARTITION BY series_id
                    ORDER BY
                        ABS(observed_at - (latest_at - :lookback)),
                        observed_at
                ) AS closeness
            FROM chosen
            JOIN readings ON time_series_id = series_id
            WHERE level_ft IS NOT NULL
              AND observed_at
                  BETWEEN latest_at - :lookback - :tolerance
                  AND latest_at - :lookback + :tolerance
        )
        SELECT
            gauges.*,
            chosen.series_id,
            latest_at,
            newest.level_ft AS latest_ft,
            earlier.observed_at AS earlier_at,
            newest.level_ft - earlier.level_ft AS change_ft
        FROM chosen
        JOIN gauges ON gauges.id = chosen.gauge_id
        LEFT JOIN readings AS newest
            ON newest.time_series_id = chosen.series_id
            AND newest.observed_at = latest_at
        LEFT JOIN candidates AS earlier
            ON earlier.series_id = chosen.series_id
            AND closeness = 1
        ORDER BY gauges.id
        """,
        {
            "active_since": to_timestamp(now - config.ACTIVE_WITHIN),
            "fresh_since": to_timestamp(now - config.STALE_AFTER),
            "lookback": int(config.TREND_LOOKBACK.total_seconds()),
            "tolerance": int(config.TREND_LOOKBACK_TOLERANCE.total_seconds()),
        },
    )
    return [
        GaugeLevel(
            gauge_id=row["id"],
            name=row["name"],
            county=row["county"],
            site_type=row["site_type"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            time_series_id=row["series_id"],
            latest_at=_from_timestamp(row["latest_at"]),
            latest_ft=row["latest_ft"],
            earlier_at=_from_timestamp(row["earlier_at"]),
            change_ft=row["change_ft"],
        )
        for row in rows
    ]


def series_levels(
    connection: sqlite3.Connection, time_series_id: str, since: datetime
) -> list[tuple[datetime, float | None]]:
    """Return (time, level) for one series, oldest first."""
    rows = connection.execute(
        """
        SELECT observed_at, level_ft FROM readings
        WHERE time_series_id = ? AND observed_at >= ?
        ORDER BY observed_at
        """,
        (time_series_id, to_timestamp(since)),
    )
    return [
        (datetime.fromtimestamp(row["observed_at"], UTC), row["level_ft"])
        for row in rows
    ]


def delete_readings_before(
    connection: sqlite3.Connection, cutoff: datetime
) -> int:
    """Delete readings observed before the cutoff and return how many."""
    return connection.execute(
        "DELETE FROM readings WHERE observed_at < ?", (to_timestamp(cutoff),)
    ).rowcount


def last_success_started_at(
    connection: sqlite3.Connection,
) -> datetime | None:
    """Return when the latest successful import began, if there was one."""
    row = connection.execute(
        """
        SELECT MAX(started_at) AS started_at FROM ingestion_runs
        WHERE finished_at IS NOT NULL AND error IS NULL
        """
    ).fetchone()
    return _from_timestamp(row["started_at"])


def last_success_finished_at(
    connection: sqlite3.Connection,
) -> datetime | None:
    """Return when stored data was last brought up to date."""
    row = connection.execute(
        """
        SELECT MAX(finished_at) AS finished_at FROM ingestion_runs
        WHERE error IS NULL
        """
    ).fetchone()
    return _from_timestamp(row["finished_at"])


def start_run(connection: sqlite3.Connection, started_at: datetime) -> int:
    """Record that an import has begun and return its ID."""
    cursor = connection.execute(
        "INSERT INTO ingestion_runs (started_at) VALUES (?)",
        (to_timestamp(started_at),),
    )
    assert cursor.lastrowid is not None  # Always set after an INSERT.
    return cursor.lastrowid


def finish_run(
    connection: sqlite3.Connection,
    run_id: int,
    finished_at: datetime,
    counts: SaveCounts = SaveCounts(added=0, revised=0),
    error: str | None = None,
) -> None:
    """Record how an import ended."""
    connection.execute(
        """
        UPDATE ingestion_runs
        SET finished_at = ?, rows_added = ?, rows_revised = ?, error = ?
        WHERE id = ?
        """,
        (
            to_timestamp(finished_at),
            counts.added,
            counts.revised,
            error,
            run_id,
        ),
    )


def to_timestamp(moment: datetime) -> int:
    """Convert a time to the whole UTC seconds stored in the database."""
    if moment.tzinfo is None:
        raise ValueError("time must have a time zone")
    return int(moment.timestamp())


def _from_timestamp(seconds: int | None) -> datetime | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, UTC)
