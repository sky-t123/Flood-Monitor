"""Checks on the map page. Its behavior needs a browser, so it is not here."""

import re
from pathlib import Path

import pytest

from floodmap import config
from floodmap.trends import Status
from floodmap.web.app import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "test.db").test_client()


def test_page_shows_the_safety_disclaimer(client) -> None:
    text = re.sub(r"<[^>]+>|\s+", " ", client.get("/").text)

    assert (
        "Unofficial student project using provisional USGS data. "
        "Not for safety decisions. For flood warnings, visit weather.gov"
    ) in re.sub(r" +", " ", text)


def test_page_uses_the_configured_map_tiles(client) -> None:
    html = client.get("/").text

    assert config.TILE_URL in html
    assert config.TILE_CREDIT in html


def test_every_local_file_on_the_page_exists(client) -> None:
    paths = re.findall(r'(?:src|href)="(/[^"]+)"', client.get("/").text)

    assert len(paths) >= 5
    for path in paths:
        assert client.get(path).status_code == 200, path


def test_every_status_has_a_name_and_shape(client) -> None:
    script = client.get("/static/js/status.js").text

    for status in Status:
        assert re.search(rf"^  {status}: \{{\s*$", script, re.MULTILINE), status


def test_page_never_claims_a_gauge_is_flooding() -> None:
    web = Path(create_app.__code__.co_filename).parent
    files = [*web.glob("templates/*.html"), *web.glob("static/js/*.js")]

    assert files
    for file in files:
        assert "flooding" not in file.read_text(encoding="utf-8").lower()
