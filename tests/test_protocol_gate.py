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
        "src/rco/commands/map.py",
        "src/rco/core/gitread.py",
        "src/rco/core/build.py",
    ):
        assert any(fnmatch.fnmatch(path, p) for p in pats), path
    # the workflow is judged by content, not by path (see the selector tests below)
    assert ".github/workflows/ci.yml" not in pats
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


# --- selector behavior on real diffs -------------------------------------------------

WORKFLOW = ".github/workflows/ci.yml"


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str | None]) -> str:
    for rel, text in files.items():
        path = repo / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")
    return _git(repo, "rev-parse", "HEAD")


def _select(repo: Path, base: str, head: str, out: Path) -> str:
    output = out / "github_output"
    output.write_text("", encoding="utf-8")
    env = dict(os.environ, EVENT_NAME="push", PUSH_BEFORE=base, PUSH_SHA=head,
               GITHUB_OUTPUT=str(output))
    proc = subprocess.run([sys.executable, "-"], cwd=repo, env=env, input=_filter_script(),
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    line = [ln for ln in output.read_text(encoding="utf-8").splitlines() if ln.startswith("run=")]
    assert len(line) == 1, output.read_text(encoding="utf-8")
    return line[0].split("=", 1)[1]


@pytest.fixture
def selector_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    base = _commit(repo, {
        WORKFLOW: CI.read_text(encoding="utf-8"),
        "README.md": "readme\n",
        "src/rco/commands/map.py": "map\n",
        "src/rco/core/gitread.py": "gitread\n",
        "src/rco/core/build.py": "build\n",
    })
    return repo, base


def _workflow() -> str:
    return CI.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", [
    "src/rco/commands/map.py",
    "src/rco/core/gitread.py",
    "src/rco/core/build.py",
])
def test_selector_runs_for_map_entry_and_update_dependencies(selector_repo, tmp_path, path):
    repo, base = selector_repo
    head = _commit(repo, {path: "changed\n"})
    assert _select(repo, base, head, tmp_path) == "true"


def test_selector_skips_unrelated_change(selector_repo, tmp_path):
    repo, base = selector_repo
    head = _commit(repo, {"README.md": "edited\n"})
    assert _select(repo, base, head, tmp_path) == "false"


def test_selector_skips_workflow_pin_bump(selector_repo, tmp_path):
    repo, base = selector_repo
    text = _workflow()
    bumped = re.sub(r"(si4ai/\.github/\.github/workflows/ci-core\.yml@)[0-9a-f]{40}",
                    lambda m: m.group(1) + "0" * 40, text)
    assert bumped != text
    head = _commit(repo, {WORKFLOW: bumped})
    assert _select(repo, base, head, tmp_path) == "false"


def test_selector_skips_edit_to_another_job(selector_repo, tmp_path):
    repo, base = selector_repo
    text = _workflow()
    edited = text.replace("  hidden_code_report:\n", "  hidden_code_report:\n    # edited\n", 1)
    assert edited != text
    head = _commit(repo, {WORKFLOW: edited})
    assert _select(repo, base, head, tmp_path) == "false"


@pytest.mark.parametrize("job", ["protocol_select", "protocol_conformance"])
def test_selector_runs_when_a_protocol_job_changes(selector_repo, tmp_path, job):
    repo, base = selector_repo
    text = _workflow()
    edited = text.replace(f"  {job}:\n", f"  {job}:\n    # edited\n", 1)
    assert edited != text
    head = _commit(repo, {WORKFLOW: edited})
    assert _select(repo, base, head, tmp_path) == "true"


def test_selector_runs_when_gate_wiring_changes(selector_repo, tmp_path):
    repo, base = selector_repo
    text = _workflow()
    edited = text.replace("      - protocol_conformance\n", "", 1)
    assert edited != text
    head = _commit(repo, {WORKFLOW: edited})
    assert _select(repo, base, head, tmp_path) == "true"


def test_selector_fails_closed_when_workflow_is_deleted(selector_repo, tmp_path):
    repo, base = selector_repo
    head = _commit(repo, {WORKFLOW: None})
    assert _select(repo, base, head, tmp_path) == "true"
