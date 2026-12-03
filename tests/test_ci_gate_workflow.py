"""ci_gate is the always-running merge gate."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ci.ci_gate import ADVISORY_JOBS, EXPECTED, SELF_WORKFLOW, evaluate, latest_runs, pending, wait_and_evaluate

WF = ROOT / ".github" / "workflows" / "ci_gate.yml"
SCRIPT = ROOT / "ci" / "ci_gate.py"
CI = ROOT / ".github" / "workflows" / "ci.yml"


def test_gate_lives_outside_the_watched_ci_yml():
    text = WF.read_text(encoding="utf-8")
    assert "ci_gate:" in text
    assert "if: always()" in text
    assert "python3 ci/ci_gate.py --wait" in text
    # ci.yml is watched by config_tamper; this change must not touch it.
    assert "ci_gate" not in CI.read_text(encoding="utf-8")


def test_evaluate_treats_skipped_and_success_as_ok():
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "spin", "conclusion": "skipped"},
            {"name": "package", "conclusion": "skipped"},
            {"name": "config_tamper", "conclusion": "success"},
            {"name": "readme_ledger", "conclusion": "success"},
            {"name": "hygiene / hygiene_report", "conclusion": "success"},
        ]
    )
    assert ok and bad == []


def test_evaluate_fails_on_failure_or_cancelled():
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "failure"},
            {"name": "spin", "conclusion": "skipped"},
        ]
    )
    assert not ok and "pytest=failure" in bad
    ok, bad, _ = evaluate(
        [
            {"name": "readme_ledger", "conclusion": "cancelled"},
        ]
    )
    assert not ok and "readme_ledger=cancelled" in bad


def test_pending_waits_for_every_expected_workflow():
    runs = [{"name": "CI", "status": "completed"}]
    assert "missing workflow hygiene_gate" in pending("pull_request", runs, [])
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    assert pending("pull_request", runs, []) == []
    runs[-1] = {"name": "pr_text", "status": "in_progress"}
    assert pending("pull_request", runs, []) == ["run pr_text=in_progress"]
    jobs = [{"name": "pytest", "status": "in_progress", "conclusion": ""}]
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    assert "job pytest=in_progress" in pending("pull_request", runs, jobs)


def test_pending_push_and_merge_group_do_not_wait_for_pr_text():
    """pr_text.yml has no push or merge_group trigger, so the gate must
    not wait for it there. Waiting for it on merge_group is what stuck
    #170 in main's merge queue.
    """
    runs = [{"name": n, "status": "completed"} for n in EXPECTED if n != "pr_text"]
    assert pending("merge_group", runs, []) == []
    assert pending("push", runs, []) == []
    assert "missing workflow pr_text" in pending("pull_request", runs, [])


def test_pending_push_and_merge_group_still_wait_for_core_workflows():
    """The skip is only pr_text. Clearing expected in that branch
    (`expected = []`) would stop waiting for CI, hygiene_gate and
    Validator checks on push and merge_group.
    """
    for event in ("push", "merge_group"):
        reasons = pending(event, [], [])
        assert "missing workflow CI" in reasons
        assert "missing workflow hygiene_gate" in reasons
        assert "missing workflow Validator checks" in reasons
        assert "missing workflow pr_text" not in reasons


def test_wait_fails_when_pytest_is_red_even_if_others_are_green():
    expected_runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate(EXPECTED, 1)]
    jobs = [
        {"name": "pytest", "conclusion": "failure", "status": "completed"},
        {"name": "config_tamper", "conclusion": "success", "status": "completed"},
        {"name": "spin", "conclusion": "skipped", "status": "completed"},
    ]

    def collector(repo, sha, token):
        return expected_runs, jobs

    rc = wait_and_evaluate(
        "si4ai/repo-context-optimizer",
        "abc",
        "token",
        "pull_request",
        timeout=1,
        interval=0,
        sleep=lambda _n: None,
        now=lambda: 0,
        collector=collector,
    )
    assert rc == 1
    # The self workflow is not one of the expected workflows.
    assert SELF_WORKFLOW not in EXPECTED


def test_a_run_superseded_by_a_newer_run_of_the_same_workflow_is_ignored():
    # editing a PR body cancels the pr_text run in flight and starts another
    old = {"id": 7, "name": "pr_text", "event": "pull_request", "created_at": "2026-11-30T16:20:00Z",
           "conclusion": "cancelled"}
    new = {"id": 9, "name": "pr_text", "event": "pull_request", "created_at": "2026-11-30T16:21:00Z",
           "conclusion": "success"}
    ci = {"id": 8, "name": "CI", "event": "pull_request", "created_at": "2026-11-30T16:20:00Z"}
    push = {"id": 5, "name": "CI", "event": "push", "created_at": "2026-11-30T16:19:00Z"}
    assert latest_runs([old, ci, new, push]) == [ci, new, push]


def test_advisory_windows_job_does_not_fail_the_gate():
    """Card 1225: pytest_windows stays off the required set until it is
    green and stable. A red or cancelled run must not fail ci_gate.
    """
    assert "pytest_windows" in ADVISORY_JOBS
    ok, bad, results = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "failure"},
            {"name": "package", "conclusion": "skipped"},
        ]
    )
    assert ok and bad == []
    assert results["pytest_windows"] == "failure"
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "cancelled"},
        ]
    )
    assert ok and bad == []
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "failure"},
            {"name": "pytest_windows", "conclusion": "success"},
        ]
    )
    assert not ok and "pytest=failure" in bad


def test_pending_does_not_wait_for_the_advisory_windows_job():
    """A long or hung windows run must not stall ci_gate (its wait
    timeout would otherwise fail the required gate).
    """
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    jobs = [
        {"name": "pytest", "status": "completed", "conclusion": "success"},
        {"name": "pytest_windows", "status": "in_progress", "conclusion": ""},
    ]
    assert pending("pull_request", runs, jobs) == []
    jobs = [
        {"name": "pytest", "status": "in_progress", "conclusion": ""},
        {"name": "pytest_windows", "status": "in_progress", "conclusion": ""},
    ]
    reasons = pending("pull_request", runs, jobs)
    assert "job pytest=in_progress" in reasons
    assert all("pytest_windows" not in r for r in reasons)
