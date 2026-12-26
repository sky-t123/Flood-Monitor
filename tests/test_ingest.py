"""Import tests: real SQLite files, with a fake session for USGS."""

import copy
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
import requests

from fakes import make_client, reply
from floodmap import config
from floodmap.db import repository
from floodmap.ingest import run_import as run_import_at

# Just after the saved responses, so they count as recent.
NOW = datetime(2026, 12, 26, 1, 0, tzinfo=UTC)


def run_import(connection, client, now: datetime = NOW) -> bool:
    return run_import_at(connection, client, clock=lambda: now)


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
    client, _, _ = make_client(reply(latest), reply(gauges), reply())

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
        reply(latest), reply(gauges), reply(), reply(latest), reply(latest)
    )

    run_import(connection, client)
    before = stored_readings(connection)
    run_import(connection, client)

    assert stored_readings(connection) == before
    run = last_run(connection)
    assert (run["rows_added"], run["rows_revised"]) == (0, 0)
    # The gauges were already known, so their details were not refetched.
    assert len(session.calls) == 5


@pytest.mark.parametrize("new_value", ["2.35", None])
def test_revised_reading_replaces_old_value(
    connection, latest, gauges, new_value
) -> None:
    revised = copy.deepcopy(latest)
    for feature in revised["features"]:
        if feature["properties"]["monitoring_location_id"] == "USGS-02419000":
            feature["properties"]["value"] = new_value
    client, _, _ = make_client(
        reply(latest), reply(gauges), reply(), reply(revised), reply()
    )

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
    client, _, _ = make_client(
        reply(latest), reply(gauges), reply(), *failures
    )
    run_import(connection, client)
    before = stored_readings(connection)

    assert run_import(connection, client) is False

    assert stored_readings(connection) == before
    run = last_run(connection)
    assert run["error"].startswith("Usgs")
    assert run["finished_at"] is not None


def test_new_gauge_is_retried_without_blocking_others(
    connection, latest, gauges, caplog
) -> None:
    newcomer = copy.deepcopy(latest["features"][0])
    newcomer["properties"]["monitoring_location_id"] = "USGS-99999999"
    newcomer["properties"]["time_series_id"] = "new-series"
    newcomer_details = copy.deepcopy(gauges["features"][0])
    newcomer_details["id"] = "USGS-99999999"
    # A reading from a gauge already known, to show it is still saved.
    update = copy.deepcopy(latest["features"][0])
    update["properties"]["time"] = "2026-12-26T00:59:00+00:00"
    client, session, _ = make_client(
        reply(latest),
        reply(gauges),
        reply(),
        # The new gauge's details fail during the second run.
        reply({"features": [update, newcomer]}),
        reply(status=400),
        reply(),
        # By the third run, USGS is working again.
        reply(latest),
        reply({"features": [newcomer]}),
        reply({"features": [newcomer_details]}),
    )
    run_import(connection, client)

    assert run_import(connection, client, NOW + timedelta(hours=2)) is False
    assert len(stored_readings(connection)) == 5
    assert "Skipped 1 readings" in caplog.text

    assert run_import(connection, client, NOW + timedelta(hours=4)) is True
    assert len(stored_readings(connection)) == 6
    # It asked again from the first run, not the incomplete second one.
    history_request = session.calls[7]["params"]
    assert history_request["last_modified"] == "2026-12-26T00:00:00Z/.."


def test_new_gauge_with_unusable_details_is_not_retried(
    connection, latest, gauges
) -> None:
    newcomer = copy.deepcopy(latest["features"][0])
    newcomer["properties"]["monitoring_location_id"] = "USGS-99999999"
    no_location = {**gauges["features"][0], "geometry": None}
    client, _, _ = make_client(
        reply(latest),
        reply(gauges),
        reply(),
        reply({"features": [newcomer]}),
        reply({"features": [no_location]}),
        reply(),
    )
    run_import(connection, client)

    # Asking again would not help, so this must not fail every later run.
    assert run_import(connection, client) is True


def test_first_import_fails_without_gauge_details(connection, latest) -> None:
    client, _, _ = make_client(reply(latest), reply(status=400))

    assert run_import(connection, client) is False
    assert stored_readings(connection) == []


def test_save_error_undoes_the_whole_batch(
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


def test_first_run_backfills_then_later_runs_ask_for_changes(
    connection, latest, gauges
) -> None:
    client, session, _ = make_client(
        reply(latest), reply(gauges), reply(), reply(latest), reply()
    )

    run_import(connection, client)
    run_import(connection, client, NOW + timedelta(minutes=15))

    backfill, update = session.calls[2]["params"], session.calls[4]["params"]
    assert backfill["datetime"] == "2026-12-19T01:00:00Z/.."
    assert "last_modified" not in backfill
    # One hour before the first run began.
    assert update["last_modified"] == "2026-12-26T00:00:00Z/.."


def test_history_adds_readings_the_latest_request_misses(
    connection, latest, gauges
) -> None:
    earlier = copy.deepcopy(latest)
    for feature in earlier["features"]:
        feature["properties"]["time"] = "2026-12-25T23:45:00+00:00"
    client, _, _ = make_client(reply(latest), reply(gauges), reply(earlier))

    run_import(connection, client)

    assert len(stored_readings(connection)) == 8


def test_interrupted_backfill_keeps_progress_and_starts_over(
    connection, latest, gauges
) -> None:
    url = f"{config.USGS_BASE_URL}/continuous/items?cursor=2"
    first_page = copy.deepcopy(latest)
    first_page["links"] = [{"rel": "next", "href": url}]
    for feature in first_page["features"]:
        feature["properties"]["time"] = "2026-12-20T00:00:00+00:00"
    client, session, _ = make_client(
        reply(latest),
        reply(gauges),
        reply(first_page),
        reply(status=400),
        reply(latest),
        reply(),
    )

    assert run_import(connection, client) is False
    assert len(stored_readings(connection)) == 8
    assert last_run(connection)["rows_added"] == 8

    assert run_import(connection, client) is True
    # Still a full backfill, because no run had succeeded.
    assert "last_modified" not in session.calls[-1]["params"]


def test_old_readings_are_deleted_and_not_added_back(
    connection, latest, gauges
) -> None:
    client, _, _ = make_client(
        reply(latest), reply(gauges), reply(), reply(latest), reply()
    )
    run_import(connection, client)

    much_later = NOW + config.KEEP_READINGS_FOR + timedelta(days=1)
    assert run_import(connection, client, much_later) is True

    assert stored_readings(connection) == []
    assert last_run(connection)["rows_added"] == 0
