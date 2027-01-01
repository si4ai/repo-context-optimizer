"""The per-user facts db is isolated so tests never write ~/.cache/rco."""
import os

import pytest

# Isolate collection-time subprocesses too; some tests copy the environment at import.
os.environ["AED_TELEMETRY_PATH"] = "off"


@pytest.fixture(autouse=True)
def _isolate_cli_telemetry(monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")


@pytest.fixture(autouse=True)
def _isolate_facts_db(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("facts") / "facts.db"
    monkeypatch.setenv("RCO_FACTS_DB", str(path))
    monkeypatch.setenv("RCO_WORKERS", "1")


@pytest.fixture(autouse=True)
def _fixed_container_image(monkeypatch):
    """The pass record's container component reads the host (rco.ci.env): pin it,
    so a suite run inside a container keys like one on a plain runner. Tests of
    the container check fake the host and clear this."""
    monkeypatch.setenv("RCO_CONTAINER_IMAGE", "rco-tests@sha256:" + "0" * 64)


@pytest.fixture(scope="session")
def outer_github_step_summary(tmp_path_factory: pytest.TempPathFactory):
    """A stand-in for the CI summary, set on the env before test fixtures."""
    path = tmp_path_factory.mktemp("ci") / "github_step_summary.md"
    path.write_text("OUTER\n", encoding="utf-8")
    previous = os.environ.get("GITHUB_STEP_SUMMARY")
    os.environ["GITHUB_STEP_SUMMARY"] = str(path)
    try:
        yield path
    finally:
        if previous is None:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
        else:
            os.environ["GITHUB_STEP_SUMMARY"] = previous


@pytest.fixture(autouse=True)
def isolate_github_step_summary(monkeypatch, outer_github_step_summary):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
