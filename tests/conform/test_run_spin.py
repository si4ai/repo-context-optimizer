"""rco conform with the spin backend: CLI results, tiers, scoping and telemetry."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from rco import cli
from rco.core.output import Exit

needs_spin = pytest.mark.skipif(shutil.which("spin") is None or shutil.which("gcc") is None,
                                reason="spin and gcc are needed")

SAFE = "byte x = 0;\nactive proctype A() { x = 1 }\nltl p1 { [] (x != 3) }\n"
BAD = "byte x = 0;\nactive proctype A() { x = 3 }\nltl p1 { [] (x != 3) }\n"

MANIFEST = '''
version = 1

[protocol.safe]
mode = "enforced"
backend = "spin"
model = "verify/safe.pml"
code = ["src/safe.py"]
tests = ["src/safe.py"]
concurrency_tests = ["src/safe.py"]

[[protocol.safe.checks]]
id = "p1"
expect = "pass"

[protocol.other]
mode = "shadow"
backend = "spin"
model = "verify/safe.pml"
code = ["src/other.py"]
'''


def _git(repo: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", *args], cwd=repo, check=True, env=env, capture_output=True)


def _repo(tmp_path: Path, manifest: str = MANIFEST, model: str = SAFE) -> Path:
    repo = tmp_path / "repo"
    (repo / "verify").mkdir(parents=True)
    (repo / "src").mkdir()
    _git(repo, "init", "-q")
    (repo / "conformance.toml").write_text(manifest, encoding="utf-8")
    (repo / "verify" / "safe.pml").write_text(model, encoding="utf-8")
    (repo / "src" / "safe.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "src" / "other.py").write_text("y = 1\n", encoding="utf-8")
    (repo / "README.md").write_text("readme\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


@needs_spin
def test_cli_spin_pass_is_clean(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    log = tmp_path / "log.txt"
    assert cli.main(["conform", "--repo", str(repo), "--log", str(log)]) == Exit.OK
    assert capsys.readouterr().out == ""
    text = log.read_text(encoding="utf-8")
    assert "spin " in text and "exhaustive True" in text


@needs_spin
def test_cli_spin_counterexample_fails_enforced(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path, model=BAD)
    assert cli.main(["conform", "--repo", str(repo), "--protocol", "safe"]) == Exit.FINDINGS
    out = capsys.readouterr().out
    assert out.startswith("- safe:") and "counterexample" in out


@needs_spin
def test_cli_mutant_expectation(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    manifest = MANIFEST.replace('expect = "pass"', 'expect = "violation"')
    repo = _repo(tmp_path, manifest, BAD)
    assert cli.main(["conform", "--repo", str(repo), "--protocol", "safe"]) == Exit.OK
    repo2 = _repo(tmp_path / "b", manifest, SAFE)
    assert cli.main(["conform", "--repo", str(repo2), "--protocol", "safe"]) == Exit.FINDINGS


@needs_spin
def test_pr_tier_skips_untouched_protocols_and_release_tier_runs_all(tmp_path, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("changed\n", encoding="utf-8")
    log = tmp_path / "pr.log"
    assert cli.main(["conform", "--repo", str(repo), "--base", "HEAD", "--log", str(log)]) == Exit.OK
    text = log.read_text(encoding="utf-8")
    assert "protocols skipped: other, safe" in text or "safe" in text.split("protocols skipped:")[1].splitlines()[0]
    log2 = tmp_path / "rel.log"
    assert cli.main(["conform", "--repo", str(repo), "--base", "HEAD", "--tier", "release", "--log", str(log2)]) == Exit.OK
    text2 = log2.read_text(encoding="utf-8")
    checked = text2.split("protocols checked:")[1].splitlines()[0]
    assert "safe" in checked and "other" in checked


@needs_spin
def test_pr_tier_runs_a_touched_protocol(tmp_path, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    (repo / "src" / "safe.py").write_text("x = 2\n", encoding="utf-8")
    log = tmp_path / "pr.log"
    assert cli.main(["conform", "--repo", str(repo), "--base", "HEAD", "--log", str(log)]) == Exit.OK
    text = log.read_text(encoding="utf-8")
    checked = text.split("protocols checked:")[1].splitlines()[0]
    skipped = text.split("protocols skipped:")[1].splitlines()[0]
    assert "safe" in checked and "other" in skipped


def test_defines_reject_shell_syntax(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    manifest = MANIFEST.replace('code = ["src/safe.py"]', 'code = ["src/safe.py"]\ndefines = ["X=1; rm"]', 1)
    repo = _repo(tmp_path, manifest)
    assert cli.main(["conform", "--repo", str(repo)]) == Exit.USAGE


@needs_spin
def test_run_record_written_for_spin_run(tmp_path, monkeypatch):
    target = tmp_path / "telemetry.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(target))
    repo = _repo(tmp_path)
    assert cli.main(["conform", "--repo", str(repo)]) == Exit.OK
    records = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
    assert any(r.get("schema") == "rco.conform.run/1" and r.get("pass", 0) >= 1 for r in records)


@needs_spin
def test_pr_tier_catches_new_python_bypass_file(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    manifest = '''
version = 1

[protocol.hold_proto]
mode = "enforced"
backend = "spin"
model = "verify/safe.pml"
code = ["src/safe.py"]
state_stores = ["hold"]
tests = ["src/safe.py"]
concurrency_tests = ["src/safe.py"]

[[protocol.hold_proto.checks]]
id = "p1"
expect = "pass"
'''
    repo = _repo(tmp_path, manifest=manifest)
    (repo / "src" / "sneaky_bypass.py").write_text(
        'def clear(cur):\n    cur.execute("UPDATE hold SET desk_id = NULL")\n',
        encoding="utf-8",
    )
    code = cli.main(["conform", "--repo", str(repo), "--base", "HEAD", "--tier", "pr"])
    assert code == Exit.FINDINGS
    out = capsys.readouterr().out
    assert "bypass" in out and "sneaky_bypass.py" in out


@needs_spin
def test_shadow_mode_logs_model_failure_details_and_cache_preserves_exhaustive(tmp_path, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path, model=BAD)
    log = tmp_path / "shadow.log"
    assert cli.main(["conform", "--repo", str(repo), "--protocol", "other", "--log", str(log)]) == Exit.OK
    text = log.read_text(encoding="utf-8")
    assert "shadow other: check" in text and "counterexample" in text

    # Cached PR run preserves exhaustive True and depth
    repo_ok = _repo(tmp_path / "ok")
    log1 = tmp_path / "run1.log"
    log2 = tmp_path / "run2.log"
    assert cli.main(["conform", "--repo", str(repo_ok), "--protocol", "safe", "--log", str(log1)]) == Exit.OK
    assert cli.main(["conform", "--repo", str(repo_ok), "--protocol", "safe", "--log", str(log2)]) == Exit.OK
    text2 = log2.read_text(encoding="utf-8")
    assert "cached 1" in text2 and "exhaustive True" in text2 and "depth None" not in text2
