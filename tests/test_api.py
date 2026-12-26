"""API tests, using a small database and a fixed clock."""

import sqlite3
from datetime import timedelta

import pytest

from floodmap.db import repository
from floodmap.db.repository import SaveCounts
from floodmap.web import api as api_module
from floodmap.web.app import create_app
from samples import NOW, store


@pytest.fixture
def database(tmp_path):
    connection = repository.connect(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def client(database, tmp_path):
    return create_app(tmp_path / "test.db", clock=lambda: NOW).test_client()


@pytest.fixture
def four_gauges(database) -> None:
    levels = {
        "fast": ({0: 7.0, 180: 5.0}, "Macon County"),
        "slow": ({0: 5.5, 180: 5.0}, "Macon County"),
        "flat": ({0: 5.05, 180: 5.0}, "Mobile County"),
        "old": ({600: 9.0, 780: 5.0}, None),
    }
    for gauge, (readings, county) in levels.items():
        store(database, readings, f"{gauge}-series", gauge, county)


def record_run(database, minutes_ago: int, error: str | None = None) -> None:
    time = NOW - timedelta(minutes=minutes_ago)
    with database:
        run_id = repository.start_run(database, time)
        repository.finish_run(database, run_id, time, SaveCounts(0, 0), error)


def ids(response) -> list[str]:
    assert response.status_code == 200
    return [gauge["id"] for gauge in response.json["gauges"]]


def test_gauge_fields(client, database, four_gauges) -> None:
    record_run(database, minutes_ago=5)

    body = client.get("/api/gauges").json

    assert body["last_updated"] == "2026-12-26T11:55:00Z"
    assert body["gauges"][0] == {
        "id": "fast",
        "name": "Creek",
        "county": "Macon County",
        "site_type": "Stream",
        "latitude": 32.0,
        "longitude": -86.0,
        "status": "rising_quickly",
        "level_ft": 7.0,
        "observed_at": "2026-12-26T12:00:00Z",
        "change_ft": 2.0,
    }


def test_gauge_without_recent_data_hides_its_old_change(
    client, four_gauges
) -> None:
    [gauge] = client.get("/api/gauges?status=no_recent_data").json["gauges"]

    assert gauge["id"] == "old"
    assert gauge["level_ft"] == 9.0
    assert gauge["change_ft"] is None


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", ["fast", "flat", "old", "slow"]),
        ("county=&status=", ["fast", "flat", "old", "slow"]),
        ("county=Macon County", ["fast", "slow"]),
        ("county=macon county", ["fast", "slow"]),
        ("status=steady", ["flat"]),
        ("county=Macon County&status=rising", ["slow"]),
        ("county=Nowhere", []),
        ("county=' OR 1=1 --", []),
    ],
)
def test_gauge_filters(client, four_gauges, query, expected) -> None:
    assert ids(client.get(f"/api/gauges?{query}")) == expected


def test_rising_lists_only_rising_gauges_fastest_first(
    client, four_gauges
) -> None:
    assert ids(client.get("/api/rising")) == ["fast", "slow"]
    assert ids(client.get("/api/rising?limit=1")) == ["fast"]


def test_readings_are_in_order_and_keep_missing_values(
    client, database
) -> None:
    store(database, {0: 5.0, 15: None, 30: 4.9, 90: 4.8})

    response = client.get("/api/gauges/USGS-1/readings?hours=1")

    assert response.status_code == 200
    assert response.json["gauge"]["id"] == "USGS-1"
    assert response.json["readings"] == [
        {"observed_at": "2026-12-26T11:30:00Z", "level_ft": 4.9},
        {"observed_at": "2026-12-26T11:45:00Z", "level_ft": None},
        {"observed_at": "2026-12-26T12:00:00Z", "level_ft": 5.0},
    ]


def test_readings_default_to_seven_days(client, database) -> None:
    week = 7 * 24 * 60
    store(database, {0: 5.0, week: 4.0, week + 15: 3.0})

    body = client.get("/api/gauges/USGS-1/readings").json

    assert [r["level_ft"] for r in body["readings"]] == [4.0, 5.0]


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("/api/gauges?status=flooding", "status"),
        ("/api/gauges/fast/readings?hours=0", "hours"),
        ("/api/gauges/fast/readings?hours=169", "hours"),
        ("/api/gauges/fast/readings?hours=-5", "hours"),
        ("/api/gauges/fast/readings?hours=1.5", "hours"),
        ("/api/gauges/fast/readings?hours=abc", "hours"),
        ("/api/rising?limit=0", "limit"),
        ("/api/rising?limit=51", "limit"),
        ("/api/rising?limit=" + "9" * 5000, "limit"),
    ],
)
def test_invalid_input_is_explained(client, four_gauges, url, name) -> None:
    response = client.get(url)

    assert response.status_code == 400
    assert response.json["error"]["status"] == 400
    assert response.json["error"]["message"].startswith(f"{name} must be")


@pytest.mark.parametrize(
    "url", ["/api/gauges/unknown/readings", "/api/nothing"]
)
def test_unknown_address_is_a_json_404(client, url) -> None:
    response = client.get(url)

    assert response.status_code == 404
    assert response.json["error"]["status"] == 404


def test_wrong_method_is_a_json_405(client) -> None:
    response = client.post("/api/gauges")

    assert response.status_code == 405
    assert response.json["error"]["status"] == 405
    assert "GET" in response.headers["Allow"]


def test_unexpected_error_hides_details(client, monkeypatch) -> None:
    def fail(*_):
        raise sqlite3.OperationalError("secret detail")

    monkeypatch.setattr(api_module, "gauge_trends", fail)

    response = client.get("/api/gauges")

    assert response.status_code == 500
    assert response.json["error"]["status"] == 500
    assert "secret detail" not in response.text


def test_empty_database_still_works(client) -> None:
    assert client.get("/api/gauges").json == {
        "last_updated": None,
        "gauges": [],
    }
    assert client.get("/api/rising").json["gauges"] == []
    assert client.get("/api/health").json == {
        "status": "stale",
        "last_updated": None,
    }


@pytest.mark.parametrize(
    ("minutes_ago", "expected"), [(5, "ok"), (60, "ok"), (61, "stale")]
)
def test_health_reports_old_data(
    client, database, minutes_ago, expected
) -> None:
    record_run(database, minutes_ago)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json["status"] == expected


def test_health_ignores_failed_runs(client, database) -> None:
    record_run(database, minutes_ago=30)
    record_run(database, minutes_ago=5, error="USGS timeout")

    body = client.get("/api/health").json

    assert body == {"status": "ok", "last_updated": "2026-12-26T11:30:00Z"}


def test_website_connection_cannot_write(database, tmp_path) -> None:
    connection = repository.connect_read_only(tmp_path / "test.db")

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        connection.execute("DELETE FROM readings")
    connection.close()
