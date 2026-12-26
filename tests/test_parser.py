"""Parser tests, based on real USGS responses saved on 2026-12-25."""

import logging
from datetime import UTC, datetime

import pytest

from floodmap.usgs.errors import UsgsResponseError
from floodmap.usgs.parser import Gauge, Reading, parse_gauges, parse_readings


@pytest.fixture
def page(load_fixture):
    return load_fixture("latest_page_1.json")


def test_normal_reading(page) -> None:
    assert parse_readings(page)[0] == Reading(
        time_series_id="22d5048e31f14b6e88c08cc068efdcb1",
        monitoring_location_id="USGS-02419000",
        observed_at=datetime(2026, 12, 26, 0, 30, tzinfo=UTC),
        level_ft=2.10,
        approval_status="Provisional",
        latitude=32.47684012572784,
        longitude=-85.69495709489374,
    )


def test_missing_value_is_kept_as_none(page) -> None:
    reading = parse_readings(page)[1]

    assert reading.monitoring_location_id == "USGS-02342997"
    assert reading.level_ft is None


def test_two_series_at_one_gauge_stay_separate(load_fixture) -> None:
    readings = parse_readings(load_fixture("latest_page_2.json"))

    assert len({r.monitoring_location_id for r in readings}) == 1
    assert len({r.time_series_id for r in readings}) == 2


def test_time_with_another_offset_is_converted_to_utc(page) -> None:
    page["features"][0]["properties"]["time"] = "2026-12-25T18:30:00-06:00"

    observed_at = parse_readings(page)[0].observed_at

    assert observed_at == datetime(2026, 12, 26, 0, 30, tzinfo=UTC)
    assert observed_at.tzinfo is UTC


def test_missing_geometry_keeps_the_reading(page) -> None:
    page["features"][0]["geometry"] = None

    reading = parse_readings(page)[0]

    assert (reading.latitude, reading.longitude) == (None, None)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("value", "not a number"),
        ("value", "nan"),
        ("time", "yesterday"),
        ("time", "2026-12-26T00:30:00"),  # No UTC offset.
        ("time", None),
        ("time_series_id", None),
        ("unit_of_measure", "m"),
    ],
)
def test_malformed_record_is_skipped_and_logged(
    page, caplog, field, bad_value
) -> None:
    page["features"][0]["properties"][field] = bad_value

    with caplog.at_level(logging.WARNING):
        readings = parse_readings(page)

    assert [r.monitoring_location_id for r in readings] == ["USGS-02342997"]
    assert "Skipping malformed reading" in caplog.text


def test_record_without_value_field_is_skipped(page) -> None:
    del page["features"][0]["properties"]["value"]

    assert len(parse_readings(page)) == 1


@pytest.mark.parametrize("payload", [None, [], {}, {"features": "none"}])
def test_malformed_response_is_an_error(payload) -> None:
    with pytest.raises(UsgsResponseError):
        parse_readings(payload)


def test_error_when_every_record_is_malformed() -> None:
    with pytest.raises(UsgsResponseError):
        parse_readings({"features": [{}, "not a record"]})


def test_empty_page_has_no_readings() -> None:
    assert parse_readings({"features": []}) == []


def test_gauge_details(load_fixture) -> None:
    gauges = parse_gauges(load_fixture("gauges.json"))

    assert len(gauges) == 3
    assert gauges[2] == Gauge(
        monitoring_location_id="USGS-02419000",
        name="UPHAPEE CREEK NEAR TUSKEGEE AL",
        county="Macon County",
        site_type="Stream",
        latitude=32.47684012572784,
        longitude=-85.69495709489374,
    )


def test_gauge_without_a_county_is_kept(load_fixture) -> None:
    page = load_fixture("gauges.json")
    page["features"][0]["properties"]["county_name"] = None

    assert parse_gauges(page)[0].county is None


def test_gauge_without_a_location_is_skipped(load_fixture) -> None:
    page = load_fixture("gauges.json")
    page["features"][0]["geometry"] = None

    assert len(parse_gauges(page)) == 2
