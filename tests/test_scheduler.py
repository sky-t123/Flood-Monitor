"""Scheduler tests. The import itself is replaced with a stand-in."""

import threading
import time
from datetime import timedelta

import pytest

from floodmap import scheduler


@pytest.mark.parametrize("problem", [None, RuntimeError("bug")])
def test_keeps_running_until_stopped(monkeypatch, problem) -> None:
    stop = threading.Event()
    runs = []

    def fake_import(*_) -> bool:
        runs.append(1)
        if len(runs) == 3:
            stop.set()
        if problem:
            raise problem
        return True

    monkeypatch.setattr(scheduler, "run_import", fake_import)

    scheduler.run_until_stopped(None, None, stop, every=timedelta(0))

    assert len(runs) == 3


def test_stop_ends_a_long_wait() -> None:
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    began = time.monotonic()

    scheduler._wait_until(began + 60, stop)

    assert time.monotonic() - began < 5
