"""Runs the import on a schedule. Start it with: python -m floodmap.scheduler

This is a separate process from the website, so a slow USGS request never
holds up a visitor, and the website keeps working if this process stops.
"""

import logging
import os
import signal
import sqlite3
import threading
import time
from datetime import timedelta
from pathlib import Path

from floodmap import config
from floodmap.db import repository
from floodmap.ingest import run_import
from floodmap.usgs.client import UsgsClient

logger = logging.getLogger(__name__)


def run_until_stopped(
    connection: sqlite3.Connection,
    client: UsgsClient,
    stop: threading.Event,
    every: timedelta = config.COLLECT_EVERY,
) -> None:
    """Import now, then at regular intervals until `stop` is set."""
    while not stop.is_set():
        next_run = time.monotonic() + every.total_seconds()
        try:
            run_import(connection, client)
        except Exception:
            # One bad run should not end all future updates.
            logger.exception("Import stopped unexpectedly")
        _wait_until(next_run, stop)


def _wait_until(deadline: float, stop: threading.Event) -> None:
    # Short waits, because on Windows one long wait would ignore Ctrl+C
    # until it ended.
    while not stop.is_set() and (left := deadline - time.monotonic()) > 0:
        stop.wait(min(left, 1.0))


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    stop = threading.Event()
    # Docker sends SIGTERM to stop a container; Ctrl+C sends SIGINT.
    # Either way, let the current import finish first.
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signal_number, lambda *_: stop.set())

    path = Path(
        os.environ.get(config.DATABASE_PATH_VARIABLE)
        or config.DEFAULT_DATABASE_PATH
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = repository.connect(path)
    logger.info("Collecting into %s every %s", path, config.COLLECT_EVERY)
    try:
        run_until_stopped(connection, UsgsClient.from_environment(), stop)
    finally:
        connection.close()
    logger.info("Stopped")


if __name__ == "__main__":
    main()
