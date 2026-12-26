"""Errors raised when USGS data cannot be fetched or understood."""


class UsgsError(Exception):
    """Base class, so callers can catch any USGS problem in one place."""


class UsgsRequestError(UsgsError):
    """The request failed, even after any retries."""


class UsgsResponseError(UsgsError):
    """USGS replied, but the response was not in the expected format."""
