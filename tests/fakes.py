"""A stand-in for the network, so tests never call the live service."""

import json
from typing import Any

import requests

from floodmap.usgs.client import UsgsClient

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
