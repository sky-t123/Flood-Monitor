"""Decides whether each gauge is rising, steady, or falling.

The statuses describe how fast the water level is changing. They do not say
whether a river is flooding.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from floodmap import config
from floodmap.db import repository
from floodmap.db.repository import GaugeLevel


class Status(StrEnum):
    RISING_QUICKLY = "rising_quickly"
    RISING = "rising"
    STEADY = "steady"
    FALLING = "falling"
    NO_RECENT_DATA = "no_recent_data"


@dataclass(frozen=True, slots=True)
class GaugeTrend:
    """A gauge's level together with its status."""

    gauge: GaugeLevel
    status: Status


def gauge_trends(
    connection: sqlite3.Connection, now: datetime
) -> list[GaugeTrend]:
    """Return every active gauge with its current status."""
    return [
        GaugeTrend(gauge, classify(gauge.change_ft, gauge.latest_at, now))
        for gauge in repository.gauge_levels(connection, now)
    ]


def classify(
    change_ft: float | None, latest_at: datetime | None, now: datetime
) -> Status:
    """Turn a change in water level into a status."""
    if change_ft is None or latest_at is None:
        return Status.NO_RECENT_DATA
    if now - latest_at > config.STALE_AFTER:
        return Status.NO_RECENT_DATA

    # Subtracting decimals leaves tiny errors: 0.3 - 0.2 is just under 0.1.
    # Gauges report hundredths of a foot, so round to that first.
    change = round(change_ft, 2)
    if change >= config.RISING_QUICKLY_FEET:
        return Status.RISING_QUICKLY
    if change >= config.RISING_FEET:
        return Status.RISING
    if change <= config.FALLING_FEET:
        return Status.FALLING
    return Status.STEADY
