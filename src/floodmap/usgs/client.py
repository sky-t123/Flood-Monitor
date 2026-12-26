"""Requests data from the USGS Water Data API.

Handles timeouts, retries, rate limits, and paging. It returns raw JSON and
leaves making sense of it to the parser.
"""

import logging
import os
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from itertools import batched
from typing import Any

import requests

from floodmap import config
from floodmap.usgs.errors import UsgsRequestError, UsgsResponseError

logger = logging.getLogger(__name__)

# Problems that often clear up on their own. Other errors, such as 400 for a
# bad parameter, would fail the same way every time.
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
RETRYABLE_EXCEPTIONS = (
    requests.Timeout,
    requests.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
)


class UsgsClient:
    """A small client for the USGS endpoints this project uses."""

    def __init__(
        self,
        api_key: str | None = None,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        # Tests pass in a fake session and sleep, so they never use the
        # network or wait for a retry.
        self._session = session or requests.Session()
        self._sleep = sleep
        # Sent as a header, because URLs often end up in logs.
        self._headers = {"X-Api-Key": api_key} if api_key else {}

    @classmethod
    def from_environment(cls) -> "UsgsClient":
        """Create a client, using the optional API key if one is set."""
        key = os.environ.get(config.USGS_API_KEY_VARIABLE, "").strip()
        return cls(api_key=key or None)

    def latest_pages(self) -> Iterator[Any]:
        """Yield each page of the state's latest water level readings."""
        return self._pages(
            f"{config.USGS_BASE_URL}/latest-continuous/items",
            {
                "f": "json",
                "parameter_code": config.GAGE_HEIGHT_CODE,
                "state_name": config.STATE_NAME,
                "limit": config.USGS_PAGE_SIZE,
            },
        )

    def history_pages(
        self, observed_since: datetime, changed_since: datetime | None = None
    ) -> Iterator[Any]:
        """Yield pages of the state's readings observed since a time.

        With changed_since, include only readings that USGS has added or
        updated since then.
        """
        params = {
            "f": "json",
            "parameter_code": config.GAGE_HEIGHT_CODE,
            "state_name": config.STATE_NAME,
            "datetime": f"{_format_time(observed_since)}/..",
            "limit": config.USGS_HISTORY_PAGE_SIZE,
        }
        if changed_since is not None:
            params["last_modified"] = f"{_format_time(changed_since)}/.."
        return self._pages(
            f"{config.USGS_BASE_URL}/continuous/items", params
        )

    def gauge_pages(self, gauge_ids: Iterable[str]) -> Iterator[Any]:
        """Yield pages of details for these gauges, many per request."""
        for batch in batched(gauge_ids, config.USGS_GAUGES_PER_REQUEST):
            yield from self._pages(
                f"{config.USGS_BASE_URL}/monitoring-locations/items",
                {
                    "f": "json",
                    "id": ",".join(batch),
                    "limit": config.USGS_PAGE_SIZE,
                },
            )

    def _pages(self, url: str, params: dict[str, Any]) -> Iterator[Any]:
        next_url: str | None = url
        next_params: dict[str, Any] | None = params
        for _ in range(config.USGS_MAX_PAGES):
            page = self._get_json(next_url, next_params)
            yield page
            next_url = _next_link(page)
            if next_url is None:
                return
            next_params = None  # The next link already includes them.
            self._sleep(config.USGS_PAUSE_SECONDS)
        raise UsgsResponseError(
            f"Stopped after {config.USGS_MAX_PAGES} pages; "
            "the 'next' links may be looping"
        )

    def _get_json(self, url: str, params: dict[str, Any] | None) -> Any:
        response = self._get_with_retries(url, params)
        try:
            return response.json()
        except requests.exceptions.JSONDecodeError as error:
            raise UsgsResponseError("USGS did not return JSON") from error

    def _get_with_retries(
        self, url: str, params: dict[str, Any] | None
    ) -> requests.Response:
        for attempt in range(1, config.USGS_MAX_ATTEMPTS + 1):
            wait = config.USGS_FIRST_RETRY_SECONDS * 2 ** (attempt - 1)
            try:
                response = self._session.get(
                    url,
                    params=params,
                    headers=self._headers,
                    timeout=config.USGS_TIMEOUT_SECONDS,
                    # A redirect could send the API key to another site.
                    allow_redirects=False,
                )
            except requests.exceptions.SSLError as error:
                # A kind of ConnectionError, but waiting rarely fixes it.
                raise UsgsRequestError(
                    f"Secure connection failed: {error}"
                ) from error
            except RETRYABLE_EXCEPTIONS as error:
                problem = type(error).__name__
            except requests.RequestException as error:
                raise UsgsRequestError(f"Request failed: {error}") from error
            else:
                _log_if_nearly_rate_limited(response)
                if response.status_code == 200:
                    return response
                problem = f"HTTP {response.status_code}"
                if response.status_code not in RETRYABLE_STATUSES:
                    raise UsgsRequestError(
                        f"USGS returned {problem}: {response.text[:200]}"
                    )
                wait = max(wait, _retry_after_seconds(response))

            if attempt == config.USGS_MAX_ATTEMPTS:
                break
            if wait > config.USGS_MAX_RETRY_SECONDS:
                raise UsgsRequestError(
                    f"{problem}: USGS asked for a {wait:.0f} second wait"
                )
            logger.warning(
                "USGS request failed (%s), attempt %d of %d; "
                "retrying in %.0f seconds",
                problem,
                attempt,
                config.USGS_MAX_ATTEMPTS,
                wait,
            )
            self._sleep(wait)

        raise UsgsRequestError(
            f"Gave up after {config.USGS_MAX_ATTEMPTS} attempts: {problem}"
        )


def _format_time(time: datetime) -> str:
    return time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_link(page: Any) -> str | None:
    """Return the URL of the next page, or None on the last page."""
    try:
        urls = [
            link["href"]
            for link in page.get("links", [])
            if link.get("rel") == "next"
        ]
    except (AttributeError, KeyError, TypeError) as error:
        raise UsgsResponseError("Page has malformed links") from error
    if not urls:
        return None
    # Following a link to another site would send it the API key.
    if not str(urls[0]).startswith(f"{config.USGS_BASE_URL}/"):
        raise UsgsResponseError(f"Unexpected 'next' link: {urls[0]!r}")
    return urls[0]


def _retry_after_seconds(response: requests.Response) -> float:
    """Read the Retry-After header: a number of seconds or an HTTP date."""
    value = response.headers.get("Retry-After", "").strip()
    if not value:
        return 0.0
    if value.isdecimal():
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
    except ValueError:
        logger.warning("Ignoring unreadable Retry-After header: %r", value)
        return 0.0


def _log_if_nearly_rate_limited(response: requests.Response) -> None:
    # USGS documents this header but does not always send it.
    remaining = response.headers.get("X-RateLimit-Remaining", "")
    if (
        remaining.isdecimal()
        and int(remaining) <= config.USGS_LOW_REQUESTS_REMAINING
    ):
        logger.warning("Only %s USGS requests left", remaining)
