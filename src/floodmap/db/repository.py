"""Every SQL query in the project.

These functions do not commit. The caller decides which changes belong
together by wrapping them in `with connection:`, which commits them all or,
if something fails, none of them.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from floodmap.usgs.parser import Gauge, Reading


@dataclass(frozen=True, slots=True)
class SaveCounts:
    """How many readings were new, and how many USGS had revised."""

    added: int
    revised: int


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the database, creating the file and tables if needed."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    # SQLite ignores foreign keys unless each connection turns them on.
    connection.execute("PRAGMA foreign_keys = ON")
    # Lets the website read while the collector is writing.
    connection.execute("PRAGMA journal_mode = WAL")
    schema = resources.files("floodmap.db").joinpath("schema.sql")
    connection.executescript(schema.read_text(encoding="utf-8"))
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


def delete_readings_before(
    connection: sqlite3.Connection, time: datetime
) -> int:
    """Delete readings observed before a time and return how many."""
    return connection.execute(
        "DELETE FROM readings WHERE observed_at < ?", (to_timestamp(time),)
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
    if row["started_at"] is None:
        return None
    return datetime.fromtimestamp(row["started_at"], UTC)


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


def to_timestamp(time: datetime) -> int:
    """Convert a time to the whole UTC seconds stored in the database."""
    if time.tzinfo is None:
        raise ValueError("time must have a time zone")
    return int(time.timestamp())
