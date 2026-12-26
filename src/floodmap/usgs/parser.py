"""Turns USGS GeoJSON into Python objects. Makes no network requests."""

import logging
import math
from collections.abc import Callable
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


@dataclass(frozen=True, slots=True)
class Gauge:
    """A place where USGS measures water level."""

    monitoring_location_id: str
    name: str
    county: str | None
    site_type: str
    latitude: float
    longitude: float


def parse_readings(payload: Any) -> list[Reading]:
    """Parse one page of readings, skipping any malformed records."""
    return _parse_features(payload, _parse_reading, "reading")


def parse_gauges(payload: Any) -> list[Gauge]:
    """Parse one page of gauge details, skipping any malformed records."""
    return _parse_features(payload, _parse_gauge, "gauge")


def _parse_features[T](
    payload: Any, parse_one: Callable[[Any], T], kind: str
) -> list[T]:
    """Parse each record on a page.

    Raises UsgsResponseError if the page itself is malformed, or if it has
    records but none can be read, which suggests the format has changed.
    """
    if not isinstance(payload, dict) or not isinstance(
        payload.get("features"), list
    ):
        raise UsgsResponseError("Expected a GeoJSON object with 'features'")

    features = payload["features"]
    parsed = []
    for feature in features:
        try:
            parsed.append(parse_one(feature))
        except (KeyError, TypeError, ValueError) as error:
            record_id = feature.get("id") if isinstance(feature, dict) else None
            logger.warning(
                "Skipping malformed %s %s: %r", kind, record_id, error
            )

    if features and not parsed:
        raise UsgsResponseError(
            f"None of the {len(features)} {kind} records could be parsed"
        )
    return parsed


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


def _parse_gauge(feature: Any) -> Gauge:
    properties = feature["properties"]
    latitude, longitude = _parse_coordinates(feature["geometry"])
    if latitude is None or longitude is None:
        raise ValueError("gauge has no coordinates")
    return Gauge(
        monitoring_location_id=_required_text(feature, "id"),
        name=_required_text(properties, "monitoring_location_name"),
        county=properties.get("county_name") or None,
        site_type=_required_text(properties, "site_type"),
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
