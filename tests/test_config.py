"""Checks that the trend settings make sense together.

Editing one threshold without the others could make a status impossible to
reach, so these tests check how the values relate rather than repeating them.
"""

from datetime import timedelta

from floodmap import config


def test_thresholds_run_from_falling_to_rising_quickly() -> None:
    assert (
        config.FALLING_FEET
        < 0
        < config.RISING_FEET
        < config.RISING_QUICKLY_FEET
    )


def test_lookback_tolerance_is_positive_and_shorter_than_lookback() -> None:
    assert (
        timedelta(0)
        < config.TREND_LOOKBACK_TOLERANCE
        < config.TREND_LOOKBACK
    )


def test_stale_limit_is_positive() -> None:
    assert config.STALE_AFTER > timedelta(0)
