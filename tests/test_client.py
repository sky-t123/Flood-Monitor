"""Client tests. A fake session stands in for the network."""

import json
import logging
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any

import pytest
import requests

from floodmap import config
from floodmap.ingest import fetch_latest_readings
from floodmap.usgs.client import UsgsClient
from floodmap.usgs.errors import UsgsRequestError, UsgsResponseError

EMPTY_PAGE = {"features": [], "links": []}


def reply(
    body: Any = EMPTY_PAGE,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    text = body if isinstance(body, str) else json.dumps(body)
    response._content = text.encode()
    return response


class FakeSession:
    """Gives out prepared results in order and records each request."""

    def __init__(self, *results: requests.Response | Exception) -> None:
        self._results = list(results)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **options: Any) -> requests.Response:
        self.calls.append({"url": url, **options})
        result = self._results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def make_client(
    *results: requests.Response | Exception, api_key: str | None = None
) -> tuple[UsgsClient, FakeSession, list[float]]:
    session = FakeSession(*results)
    waits: list[float] = []
    client = UsgsClient(api_key=api_key, session=session, sleep=waits.append)
    return client, session, waits


def test_follows_next_link_and_combines_pages(load_fixture) -> None:
    first = load_fixture("latest_page_1.json")
    second = load_fixture("latest_page_2.json")
    client, session, _ = make_client(reply(first), reply(second))

    readings = fetch_latest_readings(client)

    assert len(readings) == 4
    assert session.calls[0]["params"]["state_name"] == "Alabama"
    assert "cursor=" in session.calls[1]["url"]
    # Sending the parameters again would repeat them in the URL.
    assert session.calls[1]["params"] is None


def test_every_request_has_a_timeout() -> None:
    client, session, _ = make_client(reply())

    list(client.latest_pages())

    assert session.calls[0]["timeout"] == config.USGS_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    "failure",
    [
        requests.Timeout(),
        requests.ConnectionError(),
        reply(status=429),
        reply(status=503),
    ],
    ids=["timeout", "connection", "429", "503"],
)
def test_temporary_failure_is_retried(failure) -> None:
    client, session, waits = make_client(failure, reply())

    assert list(client.latest_pages()) == [EMPTY_PAGE]
    assert len(session.calls) == 2
    assert waits == [1]


def test_gives_up_after_increasing_waits() -> None:
    client, session, waits = make_client(*[requests.Timeout()] * 4)

    with pytest.raises(UsgsRequestError, match="4 attempts"):
        list(client.latest_pages())

    assert len(session.calls) == 4
    assert waits == [1, 2, 4]


def test_waits_as_long_as_retry_after_asks() -> None:
    limited = reply(status=429, headers={"Retry-After": "20"})
    client, _, waits = make_client(limited, reply())

    list(client.latest_pages())

    assert waits == [20]


def test_retry_after_can_be_a_date() -> None:
    retry_at = datetime.now(UTC) + timedelta(seconds=30)
    header = {"Retry-After": format_datetime(retry_at, usegmt=True)}
    client, _, waits = make_client(reply(status=429, headers=header), reply())

    list(client.latest_pages())

    assert waits[0] == pytest.approx(30, abs=5)


def test_unreadable_retry_after_uses_normal_wait() -> None:
    limited = reply(status=429, headers={"Retry-After": "soon"})
    client, _, waits = make_client(limited, reply())

    list(client.latest_pages())

    assert waits == [1]


def test_very_long_retry_after_gives_up_without_waiting() -> None:
    limited = reply(status=429, headers={"Retry-After": "3600"})
    client, session, waits = make_client(limited)

    with pytest.raises(UsgsRequestError, match="3600"):
        list(client.latest_pages())

    assert len(session.calls) == 1
    assert waits == []


@pytest.mark.parametrize("status", [302, 400, 404])
def test_other_statuses_are_not_retried(status) -> None:
    client, session, _ = make_client(reply("problem", status=status))

    with pytest.raises(UsgsRequestError, match=str(status)):
        list(client.latest_pages())

    assert len(session.calls) == 1


def test_certificate_problem_is_reported_without_retrying() -> None:
    problem = requests.exceptions.SSLError("certificate verify failed")
    client, session, _ = make_client(problem)

    with pytest.raises(UsgsRequestError, match="certificate verify failed"):
        list(client.latest_pages())

    assert len(session.calls) == 1


def test_reply_that_is_not_json_is_an_error() -> None:
    client, _, _ = make_client(reply("<html>Down for maintenance</html>"))

    with pytest.raises(UsgsResponseError, match="JSON"):
        list(client.latest_pages())


def test_next_link_to_another_site_is_not_followed() -> None:
    page = {
        "features": [],
        "links": [{"rel": "next", "href": "https://example.com/items"}],
    }
    client, session, _ = make_client(reply(page), api_key="test-key")

    with pytest.raises(UsgsResponseError, match="next"):
        list(client.latest_pages())

    assert len(session.calls) == 1


def test_looping_next_links_stop(monkeypatch) -> None:
    monkeypatch.setattr(config, "USGS_MAX_PAGES", 3)
    url = f"{config.USGS_BASE_URL}/latest-continuous/items?cursor=same"
    page = {"features": [], "links": [{"rel": "next", "href": url}]}
    client, session, _ = make_client(*[reply(page)] * 4)

    with pytest.raises(UsgsResponseError, match="3 pages"):
        list(client.latest_pages())

    assert len(session.calls) == 3


def test_api_key_is_sent_as_a_header_only() -> None:
    client, session, _ = make_client(reply(), api_key="test-key")

    list(client.latest_pages())

    call = session.calls[0]
    assert call["headers"] == {"X-Api-Key": "test-key"}
    assert "test-key" not in call["url"] + str(call["params"])
    assert call["allow_redirects"] is False


@pytest.mark.parametrize(
    ("value", "expected"),
    [(" test-key ", {"X-Api-Key": "test-key"}), ("", {}), (None, {})],
)
def test_api_key_is_optional_in_environment(
    monkeypatch, value, expected
) -> None:
    if value is None:
        monkeypatch.delenv(config.USGS_API_KEY_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(config.USGS_API_KEY_VARIABLE, value)

    assert UsgsClient.from_environment()._headers == expected


def test_warns_when_few_requests_are_left(caplog) -> None:
    client, _, _ = make_client(reply(headers={"X-RateLimit-Remaining": "5"}))

    with caplog.at_level(logging.WARNING):
        list(client.latest_pages())

    assert "Only 5 USGS requests left" in caplog.text
