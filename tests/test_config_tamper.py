"""config_tamper fails only when the head config hides a finding.

A touch of a watched control file (ci.yml, test-select.toml, and the rest)
is reported, but it is not a failure on its own. That was the shared cause
of the red config_tamper checks on PRs 136, 156 and 161.
"""
from pathlib import Path
import importlib.util
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("config_tamper", ROOT / "verify" / "validator" / "config_tamper.py")
ct = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ct)


def _res(dropped=(), watched=()):
    return {
        "base": "a" * 40, "head": "b" * 40, "scanner_from": "base",
        "findings_base_config": 1, "findings_head_config": 1,
        "dropped": list(dropped), "watched_touched": list(watched),
    }


def test_watched_file_touch_alone_is_clean(capsys):
    res = _res(watched=[".github/workflows/ci.yml"])
    assert ct.report(res) == 0
    out = capsys.readouterr().out
    assert "WATCHED file touched: .github/workflows/ci.yml" in out
    assert "RESULT: CLEAN" in out


def test_dropped_finding_is_a_failure(capsys):
    dropped = [{"section": 4, "name": "control-plane", "where": "ci.yml:1",
                "reason": "control-plane file changed"}]
    res = _res(dropped=dropped)
    assert ct.report(res) == 1
    out = capsys.readouterr().out
    assert "DROPPED by head config" in out
    assert "RESULT: FINDING" in out


def test_selftest_still_catches_the_planted_hole():
    rc = subprocess.run([sys.executable, str(ROOT / "verify/validator/config_tamper.py"),
                         "--repo", str(ROOT), "--selftest"], cwd=ROOT)
    assert rc.returncode == 0


def test_json_exit_is_one_when_a_finding_is_dropped(capsys, monkeypatch):
    """--json must use the same exit as report(): 1 when a finding is
    dropped. A `return 0` after the JSON print would pass the report()
    tests and still exit clean on a hidden finding.
    """
    dropped = [{"section": 4, "name": "control-plane", "where": "ci.yml:1",
                "reason": "control-plane file changed"}]
    monkeypatch.setattr(ct, "check", lambda repo, base, head: _res(dropped=dropped))
    monkeypatch.setattr(sys, "argv", ["config_tamper.py", "--base", "a", "--head", "b", "--json"])
    assert ct.main() == 1
    data = json.loads(capsys.readouterr().out)
    assert data["dropped"]


def test_json_exit_is_zero_when_clean(capsys, monkeypatch):
    monkeypatch.setattr(ct, "check", lambda repo, base, head: _res(watched=[".github/workflows/ci.yml"]))
    monkeypatch.setattr(sys, "argv", ["config_tamper.py", "--base", "a", "--head", "b", "--json"])
    assert ct.main() == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dropped"] == []
