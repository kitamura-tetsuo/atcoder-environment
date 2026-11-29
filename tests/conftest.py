"""Keep regression tests independent of a live tracking server."""

import pytest


@pytest.fixture(autouse=True)
def isolate_tracking(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "")
