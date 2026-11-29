"""The per-user facts db is isolated so tests never write ~/.cache/rco."""
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_facts_db(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("facts") / "facts.db"
    monkeypatch.setenv("RCO_FACTS_DB", str(path))
    monkeypatch.setenv("RCO_WORKERS", "1")
