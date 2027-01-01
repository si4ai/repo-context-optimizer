"""rco conform foundation: manifest schema, no-exec rejection, 3-way results, CLI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from rco import cli
from rco.conform import manifest as mf, traces, weaken
from rco.conform.adapters import BACKENDS, BackendRegistry, BackendCapability, CodeAdapter, ModelBackendAdapter
from rco.conform.results import CheckResult, Status
from rco.conform.spec import ProtocolSpec
from rco.core.output import Exit

GOOD = '''
version = 1

[protocol.publish]
mode = "enforced"
backend = "spin"
model = "verify/model.pml"
code = ["src/update.py"]
state_stores = ["pointer"]
invariants = ["monotonic"]
tests = ["tests/test_update.py"]
concurrency_tests = ["tests/test_cas.py"]
fault_tests = ["tests/test_crash.py"]
fingerprint = "abc"
states = ["old", "new"]

[[protocol.publish.transitions]]
id = "cas"
from = "old"
to = "new"
operation = "publish"
anchors = ["src/update.py:publish"]

[[protocol.publish.checks]]
id = "p1"
expect = "pass"

[[protocol.publish.bypass_allowlist]]
path = "src/legacy.py"
reason = "read only"

[protocol.other]
mode = "shadow"
'''


def _repo(tmp_path: Path, text: str = GOOD) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "conformance.toml").write_text(text, encoding="utf-8")
    return repo


def _commit(repo: Path) -> None:
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    import os
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True, env={**os.environ, **env})


def test_cli_enforced_without_backend_fails_closed(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    code = cli.main(["conform", "--repo", str(repo)])
    out = capsys.readouterr().out
    assert code == Exit.FINDINGS
    assert out.startswith("- publish:") and "tool_error" in out


def test_cli_shadow_and_legacy_do_not_fail(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path, '[protocol.a]\nmode = "shadow"\n[protocol.b]\nmode = "legacy"\n')
    log = tmp_path / "conform.log"
    code = cli.main(["conform", "--repo", str(repo), "--log", str(log)])
    assert code == Exit.OK
    assert capsys.readouterr().out == ""
    text = log.read_text(encoding="utf-8")
    assert "protocols skipped: b" in text and "a" in text


def test_cli_json_and_invalid_manifest(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    assert cli.main(["conform", "--repo", str(repo), "--json"]) == Exit.FINDINGS
    body = json.loads(capsys.readouterr().out)
    assert body["ok"] is False and body["failures"][0]["status"] == "tool_error"
    (repo / "conformance.toml").write_text('[protocol.p]\ncommand = "x"\n', encoding="utf-8")
    assert cli.main(["conform", "--repo", str(repo)]) == Exit.USAGE
    assert "declarative" in capsys.readouterr().err


def test_cli_reports_weakening_against_base(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    _commit(repo)
    (repo / "conformance.toml").write_text(GOOD.replace('mode = "enforced"', 'mode = "shadow"'), encoding="utf-8")
    code = cli.main(["conform", "--repo", str(repo), "--base", "HEAD", "--protocol", "publish"])
    out = capsys.readouterr().out
    assert code == Exit.FINDINGS
    assert "weakening mode: enforced -> shadow" in out


def test_cli_writes_run_record(tmp_path, monkeypatch):
    target = tmp_path / "telemetry.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(target))
    repo = _repo(tmp_path, '[protocol.a]\nmode = "legacy"\n')
    assert cli.main(["conform", "--repo", str(repo)]) == Exit.OK
    records = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
    runs = [r for r in records if r.get("schema") == "rco.conform.run/1"]
    assert len(runs) == 1
    rec = runs[0]
    assert rec["schema"] == "rco.conform.run/1"
    assert rec["protocols_skipped"] == ["a"]
    assert {"pass", "fail", "tool_error", "bypass", "drift", "duration_ms"} <= set(rec)


def test_missing_manifest_is_usage_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = tmp_path / "empty"
    repo.mkdir()
    assert cli.main(["conform", "--repo", str(repo)]) == Exit.USAGE
