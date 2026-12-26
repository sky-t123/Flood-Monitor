"""Trend tests: the status rules alone, then with readings in SQLite."""

from datetime import UTC, datetime, timedelta

import pytest

from floodmap.db import repository
from floodmap.trends import Status, classify, gauge_trends
from floodmap.usgs.parser import Gauge, Reading

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (2.5, Status.RISING_QUICKLY),
        (1.0, Status.RISING_QUICKLY),
        (0.99, Status.RISING),
        (0.1, Status.RISING),
        (0.09, Status.STEADY),
        (0.0, Status.STEADY),
        (-0.09, Status.STEADY),
        (-0.1, Status.FALLING),
        (-2.5, Status.FALLING),
        (None, Status.NO_RECENT_DATA),
        # Exact thresholds that decimal subtraction pushes slightly under.
        (0.3 - 0.2, Status.RISING),
        (0.2 - 0.3, Status.FALLING),
        (4.1 - 3.1, Status.RISING_QUICKLY),
    ],
)
def test_status_for_each_change(change, expected) -> None:
    assert classify(change, NOW, NOW) is expected


def test_reading_is_stale_only_after_three_hours() -> None:
    limit = NOW - timedelta(hours=3)

    assert classify(0.0, limit, NOW) is Status.STEADY
    assert (
        classify(0.0, limit - timedelta(seconds=1), NOW)
        is Status.NO_RECENT_DATA
    )


@pytest.fixture
def connection(tmp_path):
    connection = repository.connect(tmp_path / "test.db")
    yield connection
    connection.close()


def store(connection, levels, series="series-a", gauge="USGS-1") -> None:
    """Store levels given as {minutes before NOW: feet}."""
    with connection:
        repository.save_gauges(
            connection, [Gauge(gauge, "Creek", None, "Stream", 32.0, -86.0)]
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


def only_trend(connection):
    [trend] = gauge_trends(connection, NOW)
    return trend


def test_compares_latest_with_three_hours_earlier(connection) -> None:
    store(connection, {0: 5.0, 60: 9.0, 180: 3.5, 240: 1.0})

    trend = only_trend(connection)

    assert trend.status is Status.RISING_QUICKLY
    assert trend.gauge.latest_ft == 5.0
    assert trend.gauge.change_ft == pytest.approx(1.5)
    assert trend.gauge.earlier_at == NOW - timedelta(hours=3)


def test_uses_closest_reading_to_three_hours(connection) -> None:
    store(connection, {0: 5.0, 170: 4.0, 195: 1.0})

    assert only_trend(connection).gauge.change_ft == pytest.approx(1.0)


def test_three_hours_is_measured_from_the_latest_reading(connection) -> None:
    store(connection, {60: 5.0, 180: 1.0, 240: 4.8})

    assert only_trend(connection).gauge.change_ft == pytest.approx(0.2)


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (150, Status.RISING),
        (210, Status.RISING),
        (149, Status.NO_RECENT_DATA),
        (211, Status.NO_RECENT_DATA),
    ],
)
def test_gap_beyond_tolerance_has_no_trend(
    connection, minutes, expected
) -> None:
    store(connection, {0: 5.0, minutes: 4.5})

    assert only_trend(connection).status is expected


def test_single_reading_has_no_trend_but_keeps_its_level(connection) -> None:
    store(connection, {0: 5.0})

    trend = only_trend(connection)

    assert trend.status is Status.NO_RECENT_DATA
    assert trend.gauge.latest_ft == 5.0


def test_missing_values_are_passed_over(connection) -> None:
    store(connection, {0: None, 15: 5.0, 195: None, 200: 4.5})

    trend = only_trend(connection)

    assert trend.gauge.latest_at == NOW - timedelta(minutes=15)
    assert trend.status is Status.RISING


def test_gauge_with_only_missing_values_is_still_listed(connection) -> None:
    store(connection, {0: None})

    trend = only_trend(connection)

    assert trend.status is Status.NO_RECENT_DATA
    assert trend.gauge.latest_ft is None


def test_gauge_quiet_for_over_a_week_is_left_out(connection) -> None:
    week = 7 * 24 * 60
    store(connection, {week: 5.0}, series="a", gauge="USGS-1")
    store(connection, {week + 1: 5.0}, series="b", gauge="USGS-2")

    trends = gauge_trends(connection, NOW)

    assert [trend.gauge.gauge_id for trend in trends] == ["USGS-1"]


def test_two_sensors_give_one_steady_choice(connection) -> None:
    # The second sensor reported more recently, but both are working.
    store(connection, {15: 5.0, 195: 5.0}, series="series-a")
    store(connection, {0: 7.0, 180: 5.0}, series="series-b")

    assert only_trend(connection).gauge.time_series_id == "series-a"


def test_working_sensor_is_chosen_over_a_stopped_one(connection) -> None:
    store(connection, {600: 5.0}, series="series-a")
    store(connection, {0: 7.0, 180: 7.0}, series="series-b")

    trend = only_trend(connection)

    assert trend.gauge.time_series_id == "series-b"
    assert trend.status is Status.STEADY
