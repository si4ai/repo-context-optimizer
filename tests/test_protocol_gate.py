"""Card 1633: the path-filtered protocol job and its ci_gate verdicts."""

from __future__ import annotations

import ast
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
JOBS = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
SHARED = ROOT / ".si4ai-github" / "tools" / "gate_plan.py"


def _filter_script() -> str:
    steps = JOBS["protocol_select"]["steps"]
    run = [s["run"] for s in steps if s.get("id") == "filter"]
    assert len(run) == 1
    body = run[0].split("python3 - <<'PY'\n", 1)[1]
    return body.rsplit("PY", 1)[0]


def _patterns() -> list[str]:
    block = _filter_script().split("patterns = ", 1)[1].split("]", 1)[0] + "]"
    return ast.literal_eval(block)


def test_protocol_select_always_runs_and_reports_run():
    job = JOBS["protocol_select"]
    # planned on every event (ci/gate.toml always), after the shared core job
    assert job["needs"] == "core"
    assert "'protocol_select'" in job["if"]
    assert job["outputs"]["run"] == "${{ steps.filter.outputs.run }}"


def test_path_filter_covers_models_protocol_code_tests_and_workflow():
    pats = _patterns()
    for path in (
        "verify/spin/rco_update.pml",
        "verify/spin/run.sh",
        "verify/validator/spin_gate.py",
        "src/rco/core/update.py",
        "src/rco/store/sqlite.py",
        "tests/core/test_update_props.py",
        "tests/test_spin_run.py",
        ".github/workflows/ci.yml",
    ):
        assert any(fnmatch.fnmatch(path, p) for p in pats), path
    for path in ("README.md", "docs/languages.md", "src/rco/core/diff.py"):
        assert not any(fnmatch.fnmatch(path, p) for p in pats), path


def test_filter_script_avoids_capitalized_python_literals():
    assert not re.search(r"\b(True|False|None)\b", _filter_script())


def _gate(needs: dict, plan: list[str] | None) -> int:
    if not SHARED.is_file():
        pytest.skip("si4ai/.github tools not checked out at .si4ai-github")
    env = dict(os.environ, NEEDS=json.dumps(needs), PLAN="" if plan is None else json.dumps(plan))
    proc = subprocess.run([sys.executable, "ci/protocol_gate.py"], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    return proc.returncode


def _needs(run: str, conformance: str, select: str = "success") -> dict:
    return {
        "select": {"result": "success"},
        "hygiene": {"result": "success"},
        "protocol_select": {"result": select, "outputs": {"run": run}},
        "protocol_conformance": {"result": conformance},
    }


PLAN = ["hygiene", "protocol_select"]


def test_skip_is_green_when_no_protocol_path_changed():
    assert _gate(_needs("false", "skipped"), PLAN) == 0


def test_success_is_green_when_selected():
    assert _gate(_needs("true", "success"), PLAN) == 0


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_selected_protocol_job_must_succeed(result):
    assert _gate(_needs("true", result), PLAN) == 1


def test_protocol_job_that_ran_unselected_is_red():
    assert _gate(_needs("false", "success"), PLAN) == 1


def test_failed_protocol_select_is_red():
    assert _gate(_needs("false", "skipped", select="failure"), PLAN) == 1


def test_missing_plan_is_red():
    assert _gate(_needs("false", "skipped"), None) == 1
