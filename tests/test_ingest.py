"""Import tests: real SQLite files, with a fake session for USGS."""

import copy
import sqlite3

import pytest
import requests

from fakes import make_client, reply
from floodmap.db import repository
from floodmap.ingest import run_import


@pytest.fixture
def connection(tmp_path):
    connection = repository.connect(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def latest(load_fixture):
    """Four readings from three gauges, on one page."""
    page = load_fixture("latest_page_2.json")
    page["features"] += load_fixture("latest_page_1.json")["features"]
    return page


@pytest.fixture
def gauges(load_fixture):
    return load_fixture("gauges.json")


def stored_readings(connection) -> list[tuple]:
    return [
        tuple(row)
        for row in connection.execute(
            """
            SELECT time_series_id, observed_at, level_ft, approval_status
            FROM readings ORDER BY time_series_id, observed_at
            """
        )
    ]


def last_run(connection) -> sqlite3.Row:
    return connection.execute(
        "SELECT * FROM ingestion_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()


def level_of(connection, gauge_id: str) -> float | None:
    return connection.execute(
        """
        SELECT level_ft FROM readings
        JOIN time_series ON time_series.id = readings.time_series_id
        WHERE gauge_id = ?
        """,
        (gauge_id,),
    ).fetchone()["level_ft"]


def test_first_import_saves_everything(connection, latest, gauges) -> None:
    client, _, _ = make_client(reply(latest), reply(gauges))

    assert run_import(connection, client) is True

    assert len(stored_readings(connection)) == 4
    assert level_of(connection, "USGS-02419000") == 2.10
    assert level_of(connection, "USGS-02342997") is None
    run = last_run(connection)
    assert (run["rows_added"], run["rows_revised"]) == (4, 0)
    assert run["finished_at"] >= run["started_at"]
    assert run["error"] is None


def test_importing_twice_adds_no_duplicates(
    connection, latest, gauges
) -> None:
    client, session, _ = make_client(
        reply(latest), reply(gauges), reply(latest)
    )

    run_import(connection, client)
    before = stored_readings(connection)
    run_import(connection, client)

    assert stored_readings(connection) == before
    run = last_run(connection)
    assert (run["rows_added"], run["rows_revised"]) == (0, 0)
    # The gauges were already known, so their details were not refetched.
    assert len(session.calls) == 3


@pytest.mark.parametrize("new_value", ["2.35", None])
def test_revised_reading_replaces_old_value(
    connection, latest, gauges, new_value
) -> None:
    revised = copy.deepcopy(latest)
    for feature in revised["features"]:
        if feature["properties"]["monitoring_location_id"] == "USGS-02419000":
            feature["properties"]["value"] = new_value
    client, _, _ = make_client(reply(latest), reply(gauges), reply(revised))

    run_import(connection, client)
    run_import(connection, client)

    expected = None if new_value is None else float(new_value)
    assert level_of(connection, "USGS-02419000") == expected
    assert len(stored_readings(connection)) == 4
    run = last_run(connection)
    assert (run["rows_added"], run["rows_revised"]) == (0, 1)


@pytest.mark.parametrize(
    "failures",
    [
        [requests.Timeout()] * 4,
        [reply(status=429)] * 4,
        [reply("<html>")],
        [reply({"features": "none"})],
    ],
    ids=["timeout", "429", "not JSON", "malformed"],
)
def test_usgs_failure_keeps_existing_data(
    connection, latest, gauges, failures
) -> None:
    client, _, _ = make_client(reply(latest), reply(gauges), *failures)
    run_import(connection, client)
    before = stored_readings(connection)

    assert run_import(connection, client) is False

    assert stored_readings(connection) == before
    run = last_run(connection)
    assert run["error"].startswith("Usgs")
    assert run["finished_at"] is not None


def test_new_gauge_without_details_does_not_block_others(
    connection, latest, gauges, caplog
) -> None:
    newcomer = copy.deepcopy(latest["features"][0])
    newcomer["properties"]["monitoring_location_id"] = "USGS-99999999"
    newcomer["properties"]["time_series_id"] = "new-series"
    later = {**latest, "features": [*latest["features"], newcomer]}
    client, _, _ = make_client(
        reply(latest), reply(gauges), reply(later), reply(status=400)
    )
    run_import(connection, client)

    assert run_import(connection, client) is True

    assert len(stored_readings(connection)) == 4
    assert "Skipped 1 readings" in caplog.text


def test_first_import_fails_without_gauge_details(connection, latest) -> None:
    client, _, _ = make_client(reply(latest), reply(status=400))

    assert run_import(connection, client) is False
    assert stored_readings(connection) == []


def test_save_error_undoes_the_whole_import(
    connection, latest, gauges, monkeypatch
) -> None:
    def fail(*_):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(repository, "save_readings", fail)
    client, _, _ = make_client(reply(latest), reply(gauges))

    with pytest.raises(sqlite3.OperationalError):
        run_import(connection, client)

    # The gauges were saved first, then undone along with the rest.
    assert repository.known_gauge_ids(connection) == set()
    assert "disk full" in last_run(connection)["error"]
