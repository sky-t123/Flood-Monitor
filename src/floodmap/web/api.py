"""The JSON API. It only reads the database and never calls USGS."""

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Blueprint, abort, current_app, g, request

from floodmap import config
from floodmap.db import repository
from floodmap.trends import GaugeTrend, Status, gauge_trends

api = Blueprint("api", __name__, url_prefix="/api")


@api.get("/gauges")
def list_gauges() -> dict[str, Any]:
    """List active gauges, optionally by county and status."""
    county = request.args.get("county", "").strip().casefold()
    status = _status_argument()
    trends = [
        trend
        for trend in gauge_trends(_connection(), _now())
        if (not county or (trend.gauge.county or "").casefold() == county)
        and (status is None or trend.status is status)
    ]
    return {
        "last_updated": _last_updated(),
        "gauges": [_gauge_json(trend) for trend in trends],
    }


@api.get("/gauges/<gauge_id>/readings")
def list_readings(gauge_id: str) -> dict[str, Any]:
    """List one gauge's recent readings, oldest first."""
    hours = _whole_number_argument(
        "hours", config.MAX_READING_HOURS, config.MAX_READING_HOURS
    )
    now = _now()
    trend = next(
        (
            trend
            for trend in gauge_trends(_connection(), now)
            if trend.gauge.gauge_id == gauge_id
        ),
        None,
    )
    if trend is None:
        abort(404, "There is no active gauge with that ID.")

    # The same series as the map marker, so the two always agree.
    levels = repository.series_levels(
        _connection(),
        trend.gauge.time_series_id,
        since=now - timedelta(hours=hours),
    )
    return {
        "last_updated": _last_updated(),
        "gauge": _gauge_json(trend),
        "readings": [
            {"observed_at": _time_json(time), "level_ft": level}
            for time, level in levels
        ],
    }


@api.get("/rising")
def list_rising() -> dict[str, Any]:
    """List the fastest-rising gauges, fastest first."""
    limit = _whole_number_argument(
        "limit", config.DEFAULT_RISING_LIMIT, config.MAX_RISING_LIMIT
    )
    rising = [
        trend
        for trend in gauge_trends(_connection(), _now())
        if trend.status in (Status.RISING_QUICKLY, Status.RISING)
    ]
    rising.sort(key=lambda trend: trend.gauge.change_ft, reverse=True)
    return {
        "last_updated": _last_updated(),
        "gauges": [_gauge_json(trend) for trend in rising[:limit]],
    }


@api.get("/health")
def health() -> dict[str, Any]:
    """Report whether the stored data is up to date.

    Old data is not an error here. The website still works, so a hosting
    service should not restart it because USGS or the collector is down.
    """
    updated = repository.last_success_finished_at(_connection())
    is_current = (
        updated is not None and _now() - updated <= config.UPDATES_STALE_AFTER
    )
    return {
        "status": "ok" if is_current else "stale",
        "last_updated": _time_json(updated),
    }


def close_connection(_: BaseException | None = None) -> None:
    """Close this request's database connection, if it opened one."""
    connection = g.pop("connection", None)
    if connection is not None:
        connection.close()


def _connection() -> sqlite3.Connection:
    """Return this request's connection, opening it on first use."""
    if "connection" not in g:
        g.connection = repository.connect_read_only(
            current_app.config["DATABASE_PATH"]
        )
    return g.connection


def _now() -> datetime:
    return current_app.config["CLOCK"]()


def _last_updated() -> str | None:
    return _time_json(repository.last_success_finished_at(_connection()))


def _status_argument() -> Status | None:
    text = request.args.get("status", "")
    if not text:
        return None
    try:
        return Status(text)
    except ValueError:
        abort(400, f"status must be one of: {', '.join(Status)}.")


def _whole_number_argument(name: str, default: int, maximum: int) -> int:
    text = request.args.get(name, "")
    if not text:
        return default
    # The length check avoids converting an absurdly long number.
    if text.isascii() and text.isdecimal() and len(text) <= 9:
        number = int(text)
        if 1 <= number <= maximum:
            return number
    abort(400, f"{name} must be a whole number from 1 to {maximum}.")


def _gauge_json(trend: GaugeTrend) -> dict[str, Any]:
    gauge = trend.gauge
    # An old change would be misleading next to "no recent data".
    has_trend = trend.status is not Status.NO_RECENT_DATA
    return {
        "id": gauge.gauge_id,
        "name": gauge.name,
        "county": gauge.county,
        "site_type": gauge.site_type,
        "latitude": gauge.latitude,
        "longitude": gauge.longitude,
        "status": trend.status,
        "level_ft": gauge.latest_ft,
        "observed_at": _time_json(gauge.latest_at),
        "change_ft": round(gauge.change_ft, 2) if has_trend else None,
    }


def _time_json(time: datetime | None) -> str | None:
    if time is None:
        return None
    return time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
