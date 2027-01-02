"""rco conform check-ci: graph-derived watched files and CI path filter coverage."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from rco import cli
from rco.conform import check_ci, manifest as mf
from rco.core.output import Exit

MANIFEST = '''
version = 1

[ci]
workflows = [".github/workflows/ci.yml"]
jobs = ["protocol_select"]

[protocol.publish]
mode = "enforced"
backend = "spin"
model = "verify/model.pml"
code = ["pkg/src/update.py"]
tests = ["tests/test_update.py"]
'''

SELECTOR = '''
on:
  pull_request:
jobs:
  protocol_select:
    steps:
      - run: |
          patterns = [
              "verify/**",
              "pkg/src/update.py",
              "pkg/cli.py",
              "tests/test_update.py",
              "conformance.toml",
          ]
          with open(os.environ["GITHUB_OUTPUT"], "a") as out:
              out.write("run=" + ("true" if run else "false"))
'''


def _repo(tmp_path: Path, workflow: str = SELECTOR, manifest: str = MANIFEST) -> Path:
    repo = tmp_path / "repo"
    (repo / "pkg" / "src").mkdir(parents=True)
    (repo / "verify").mkdir()
    (repo / "tests").mkdir()
    (repo / ".github" / "workflows").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "conformance.toml").write_text(manifest, encoding="utf-8")
    (repo / "verify" / "model.pml").write_text("byte x = 0;\n", encoding="utf-8")
    (repo / "pkg" / "src" / "update.py").write_text("def publish():\n    return 1\n", encoding="utf-8")
    (repo / "pkg" / "cli.py").write_text("from pkg.src.update import publish\n", encoding="utf-8")
    (repo / "tests" / "test_update.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    (repo / ".github" / "workflows" / "ci.yml").write_text(workflow, encoding="utf-8")
    return repo


def test_selector_patterns_cover_declared_files_and_callers(tmp_path):
    repo = _repo(tmp_path)
    findings, derived, trigs = check_ci.check(repo, mf.loads(MANIFEST), "conformance.toml")
    assert trigs[0].where == "jobs.protocol_select"
    assert "pkg/src/update.py" in derived.watched["publish"]
    assert findings == [], [f.markdown() for f in findings]


def test_missed_caller_fails(tmp_path):
    repo = _repo(tmp_path)
    findings, derived, _ = check_ci.check(repo, mf.loads(MANIFEST), "conformance.toml")
    narrow = SELECTOR.replace('              "pkg/cli.py",\n', "")
    (repo / ".github" / "workflows" / "ci.yml").write_text(narrow, encoding="utf-8")
    findings, derived, _ = check_ci.check(repo, mf.loads(MANIFEST), "conformance.toml")
    assert "pkg/cli.py" in derived.watched["publish"]
    assert [f.where for f in findings] == ["pkg/cli.py"]


def test_workflow_paths_filter_and_paths_ignore(tmp_path):
    wf = '''
on:
  pull_request:
    paths:
      - "verify/**"
      - "pkg/**"
      - "tests/**"
      - "conformance.toml"
jobs:
  test:
    steps:
      - run: echo hi
'''
    manifest = MANIFEST.replace('jobs = ["protocol_select"]\n', "")
    repo = _repo(tmp_path, wf, manifest)
    findings, _, trigs = check_ci.check(repo, mf.loads(manifest), "conformance.toml")
    assert trigs[0].where == "on.pull_request.paths"
    assert findings == [], [f.markdown() for f in findings]
    ignored = wf.replace('      - "conformance.toml"\n', '      - "conformance.toml"\n    paths-ignore:\n      - "pkg/src/update.py"\n')
    (repo / ".github" / "workflows" / "ci.yml").write_text(ignored, encoding="utf-8")
    findings, _, _ = check_ci.check(repo, mf.loads(manifest), "conformance.toml")
    assert any(f.where == "pkg/src/update.py" for f in findings)


def test_missing_declared_file_fails_closed(tmp_path):
    repo = _repo(tmp_path)
    (repo / "pkg" / "src" / "update.py").unlink()
    findings, _, _ = check_ci.check(repo, mf.loads(MANIFEST), "conformance.toml")
    assert any("uncertain" in f.actual for f in findings)


def test_missing_named_job_fails_closed(tmp_path):
    repo = _repo(tmp_path, "on: push\njobs:\n  test:\n    steps:\n      - run: echo hi\n")
    findings, _, _ = check_ci.check(repo, mf.loads(MANIFEST), "conformance.toml")
    assert any(f.status.value == "tool_error" for f in findings)


def test_cli_check_ci(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")
    repo = _repo(tmp_path)
    code = cli.main(["conform", "check-ci", "--repo", str(repo), "--json"])
    body = json.loads(capsys.readouterr().out)
    assert body["schema"] == "rco.conform.check-ci/1"
    assert code in (Exit.OK, Exit.FINDINGS)
    assert cli.main(["conform", "check-ci", "--repo", str(repo / "missing")]) == Exit.USAGE
