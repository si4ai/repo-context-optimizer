"""ci/gate_plan.py: select plans the jobs, ci_gate judges them (card 1485)."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github/workflows/ci.yml"
_spec = importlib.util.spec_from_file_location("gate_plan", ROOT / "ci/gate_plan.py")
gp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gp)

PR = {"EVENT_NAME": "pull_request", "PR_BASE_REF": "release/0.2.3", "PR_HEAD_REF": "card/x"}


def _needs(planned, override=None):
    jobs = yaml.safe_load(CI.read_text())["jobs"]["ci_gate"]["needs"]
    n = {j: {"result": "success" if j == "select" or j in planned else "skipped"} for j in jobs}
    n.update(override or {})
    return n


def test_docs_only_pull_request_plans_only_always_on_jobs():
    assert gp.plan({}, PR) == ["hygiene", "hygiene_report", "pr_text", "role_trailer_report"]


def test_flags_and_event_rules():
    flags = {"pytest": "true", "notice_report": "true", "diff_affected_report": "true",
             "config_tamper": "true"}
    mq = gp.plan(flags, {"EVENT_NAME": "merge_group"})
    assert "pytest" in mq and "validator_checks" in mq
    assert "notice_report" not in mq and "diff_affected_report" not in mq and "pr_text" not in mq
    assert "update_store" in gp.plan({}, {"EVENT_NAME": "push"})
    fold = dict(PR, PR_BASE_REF="main", PR_HEAD_REF="release/0.2.3")
    assert "validator_checks" in gp.plan({}, fold)


def test_green_only_when_results_match_the_plan():
    planned = gp.plan({"pytest": "true"}, PR)
    assert gp.judge(_needs(planned), planned) == []
    assert gp.judge(_needs(planned, {"pytest": {"result": "failure"}}), planned)
    assert gp.judge(_needs(planned, {"pytest": {"result": "cancelled"}}), planned)
    assert gp.judge(_needs(planned, {"package": {"result": "success"}}), planned)


def test_crashed_select_is_red_not_green_with_skips():
    needs = {j: {"result": "skipped"} for j in _needs([])}
    needs["select"] = {"result": "failure"}
    assert gp.judge(needs, None)


def test_every_job_is_gated_and_runs_only_when_planned():
    jobs = yaml.safe_load(CI.read_text())["jobs"]
    gate = jobs["ci_gate"]
    assert gate["if"] == "always()"
    assert set(gate["needs"]) == set(jobs) - {"ci_gate"}
    for name, job in jobs.items():
        if name in ("select", "ci_gate"):
            continue
        assert job["needs"] == "select", name
        assert job["if"] == f"contains(fromJSON(needs.select.outputs.plan || '[]'), '{name}')", name


def test_no_workflow_publishes_ci_gate_from_the_jobs_api():
    for p in (ROOT / ".github/workflows").glob("*.yml"):
        assert "ci_gate.py" not in p.read_text(), p.name
