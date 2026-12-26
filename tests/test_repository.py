"""Checks that the database itself enforces the important rules."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from floodmap.db import repository


@pytest.fixture
def connection(tmp_path):
    connection = repository.connect(tmp_path / "test.db")
    connection.execute(
        "INSERT INTO gauges VALUES ('G', 'Creek', NULL, 'Stream', 32, -86)"
    )
    connection.execute("INSERT INTO time_series VALUES ('S', 'G')")
    connection.commit()
    yield connection
    connection.close()


ADD_READING = """
    INSERT INTO readings
        (time_series_id, observed_at, level_ft, approval_status)
    VALUES (?, ?, ?, 'Provisional')
"""


def test_duplicate_reading_is_rejected(connection) -> None:
    connection.execute(ADD_READING, ("S", 1000, 2.0))

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        connection.execute(ADD_READING, ("S", 1000, 3.0))


def test_reading_needs_a_known_series(connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        connection.execute(ADD_READING, ("unknown", 1000, 2.0))


def test_level_must_be_a_number(connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(ADD_READING, ("S", 1000, "high"))


def test_impossible_latitude_is_rejected(connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        connection.execute(
            "INSERT INTO gauges VALUES ('X', 'Creek', NULL, 'Stream', -95, 32)"
        )


def test_data_survives_reopening(tmp_path) -> None:
    path = tmp_path / "reopen.db"
    first = repository.connect(path)
    first.execute(
        "INSERT INTO gauges VALUES ('G', 'Creek', NULL, 'Stream', 32, -86)"
    )
    first.commit()
    first.close()

    second = repository.connect(path)

    assert repository.known_gauge_ids(second) == {"G"}
    second.close()


def test_time_without_a_zone_is_rejected() -> None:
    with pytest.raises(ValueError, match="time zone"):
        repository.to_timestamp(datetime(2026, 12, 26))


def test_several_processes_can_create_the_database_at_once(tmp_path) -> None:
    # The website and collector start together, so both may find no database.
    together = threading.Barrier(4)

    def connect(path) -> None:
        together.wait()
        repository.connect(path).close()

    with ThreadPoolExecutor(4) as pool:
        for attempt in range(10):
            path = tmp_path / f"{attempt}.db"
            # Reading the results raises any error from the threads.
            list(pool.map(connect, [path] * 4))
