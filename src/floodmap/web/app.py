"""Creates the Flask app."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, render_template
from werkzeug.exceptions import HTTPException

from floodmap import config
from floodmap.db import repository
from floodmap.ingest import utc_now
from floodmap.web.api import api, close_connection


def create_app(
    database_path: Path | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> Flask:
    """Build the app. Tests pass their own database and a fixed clock."""
    app = Flask(__name__)
    app.config["DATABASE_PATH"] = database_path or config.database_path()
    app.config["CLOCK"] = clock
    # Keep fields in the order they are written, not alphabetical.
    app.json.sort_keys = False

    # Create the tables, so the site works before the first import.
    repository.connect(app.config["DATABASE_PATH"]).close()

    app.add_url_rule("/", view_func=_home_page)
    app.register_blueprint(api)
    app.register_error_handler(HTTPException, _error_as_json)
    app.teardown_appcontext(close_connection)
    return app


def _home_page() -> str:
    """Serve the map page. Its scripts then load the data from the API."""
    return render_template(
        "index.html",
        tiles={
            "url": config.TILE_URL,
            "credit": config.TILE_CREDIT,
            "max_zoom": config.TILE_MAX_ZOOM,
        },
    )


def _error_as_json(error: HTTPException) -> Response:
    """Give every error the same JSON format.

    Flask turns unexpected exceptions into a generic 500 before calling
    this, so internal details go to the log and not to the visitor.
    """
    # Start from the original response to keep headers such as Allow.
    response = error.get_response()
    response.data = json.dumps(
        {"error": {"status": error.code, "message": error.description}}
    )
    response.content_type = "application/json"
    return response
