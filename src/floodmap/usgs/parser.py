"""Turns USGS GeoJSON into Python objects. Makes no network requests."""

import logging
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from floodmap.usgs.errors import UsgsResponseError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Reading:
    """One water level measurement from one time series."""

    time_series_id: str
    monitoring_location_id: str
    observed_at: datetime  # Always UTC.
    level_ft: float | None  # None when USGS reports the value as missing.
    approval_status: str
    latitude: float | None
    longitude: float | None


def parse_readings(payload: Any) -> list[Reading]:
    """Parse one page of readings, skipping any malformed records.

    Raises UsgsResponseError if the page itself is malformed, or if it has
    records but none can be read, which suggests the format has changed.
    """
    if not isinstance(payload, dict) or not isinstance(
        payload.get("features"), list
    ):
        raise UsgsResponseError("Expected a GeoJSON object with 'features'")

    features = payload["features"]
    readings = []
    for feature in features:
        try:
            readings.append(_parse_reading(feature))
        except (KeyError, TypeError, ValueError) as error:
            record_id = feature.get("id") if isinstance(feature, dict) else None
            logger.warning(
                "Skipping malformed reading %s: %r", record_id, error
            )

    if features and not readings:
        raise UsgsResponseError(
            f"None of the {len(features)} readings could be parsed"
        )
    return readings


def _parse_reading(feature: Any) -> Reading:
    properties = feature["properties"]
    unit = properties["unit_of_measure"]
    if unit != "ft":
        raise ValueError(f"expected unit 'ft', got {unit!r}")

    latitude, longitude = _parse_coordinates(feature.get("geometry"))
    return Reading(
        time_series_id=_required_text(properties, "time_series_id"),
        monitoring_location_id=_required_text(
            properties, "monitoring_location_id"
        ),
        observed_at=_parse_time(properties["time"]),
        level_ft=_parse_level(properties["value"]),
        approval_status=_required_text(properties, "approval_status"),
        latitude=latitude,
        longitude=longitude,
    )


def _required_text(properties: dict[str, Any], name: str) -> str:
    value = properties[name]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be non-empty text, got {value!r}")
    return value


def _parse_time(text: str) -> datetime:
    time = datetime.fromisoformat(text)
    if time.tzinfo is None:
        raise ValueError(f"time has no UTC offset: {text!r}")
    return time.astimezone(UTC)


def _parse_level(value: str | None) -> float | None:
    if value is None:
        return None
    level = float(value)
    # float() accepts "nan" and "inf", which are not real water levels.
    if not math.isfinite(level):
        raise ValueError(f"level is not a finite number: {value!r}")
    return level


def _parse_coordinates(
    geometry: dict[str, Any] | None,
) -> tuple[float | None, float | None]:
    """Return (latitude, longitude), the reverse of GeoJSON's order."""
    if geometry is None:
        return None, None
    longitude, latitude = geometry["coordinates"][:2]
    return float(latitude), float(longitude)
