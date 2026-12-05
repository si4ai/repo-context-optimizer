"""ci_gate is the always-running merge gate."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import http.client
import urllib.error

import pytest

import ci.ci_gate as gate
from ci.ci_gate import (ADVISORY_JOBS, EXPECTED, MAIN_EXPECTED_JOBS, RELEASE_WORKFLOW, SELF_WORKFLOW, SIGNAL_JOBS,
                        SETTLE_SLEEP_S, SETTLE_TRIES, evaluate, evaluate_once, lagging_unfinished, latest_runs,
                        finished_runs, pending, settle_jobs, wait_and_evaluate)

WF = ROOT / ".github" / "workflows" / "ci_gate.yml"
SCRIPT = ROOT / "ci" / "ci_gate.py"
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_no_workflow_holds_a_runner_to_wait_for_jobs():
    """A polling ci_gate job holds a runner until the tests it waits for
    finish. When many of those jobs are in flight they starve the test
    jobs (org concurrent-job limit). The gate must decide in one pass
    and exit, from a short final job in each watched workflow."""
    for name in ("ci_gate.yml", "ci.yml", "hygiene_gate.yml", "pr_text.yml", "validator.yml"):
        text = _workflow(name)
        assert "ci/ci_gate.py --wait" not in text
        assert "timeout-minutes: 60" not in text or name != "ci_gate.yml"


def test_each_watched_workflow_has_a_final_signal_job():
    import yaml
    needed = {
        "ci.yml": [
            "select", "pytest", "pytest_windows", "package", "hidden_code_report",
            "hygiene_report", "role_trailer_report", "notice_report",
            "diff_affected_report", "update_store",
        ],
        "hygiene_gate.yml": ["select", "hygiene", "copy_matches_shared"],
        "pr_text.yml": ["pr_text"],
        "validator.yml": ["select", "readme_ledger", "pytest_full", "config_tamper"],
    }
    for name, expect in needed.items():
        data = yaml.safe_load(_workflow(name))
        job = data["jobs"]["ci_gate_signal"]
        assert job["if"].replace(" ", "").startswith("always()")
        got = job["needs"] if isinstance(job["needs"], list) else [job["needs"]]
        assert set(got) == set(expect)
        assert int(job["timeout-minutes"]) <= 5
        assert job["permissions"]["checks"] == "write"
        assert job["permissions"]["actions"] == "read"
        blob = yaml.dump(job)
        assert "ci/ci_gate.py --once --publish-check" in blob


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



def _flaky_get(failures):
    """A stand-in for ci_gate._get: raise each of failures, then answer."""
    calls = []

    def fake(url, token):
        calls.append(url)
        if len(calls) <= len(failures):
            raise failures[len(calls) - 1]
        return {"ok": True}

    return fake, calls


def test_api_retries_a_dropped_connection_with_backoff(monkeypatch):
    # the failure that failed ci_gate twice on #202: GitHub closed the connection
    fake, calls = _flaky_get([http.client.RemoteDisconnected("Remote end closed connection without response"),
                              urllib.error.URLError(ConnectionResetError(104, "reset")),
                              TimeoutError("timed out")])
    monkeypatch.setattr(gate, "_get", fake)
    naps = []
    assert gate._api("https://api.github.com/x", "t", sleep=naps.append, rand=lambda: 0.0) == {"ok": True}
    assert len(calls) == 4
    assert naps == [2.0, 4.0, 8.0]


def test_api_retries_github_5xx_but_not_a_rate_limit_or_a_real_4xx(monkeypatch):
    err = lambda code: urllib.error.HTTPError("u", code, "m", {}, None)  # noqa: E731
    fake, calls = _flaky_get([err(502), err(503)])
    monkeypatch.setattr(gate, "_get", fake)
    assert gate._api("u", "t", sleep=lambda _n: None) == {"ok": True}
    for code in (401, 403, 404, 429):
        fake, calls = _flaky_get([err(code)])
        monkeypatch.setattr(gate, "_get", fake)
        with pytest.raises(urllib.error.HTTPError):
            gate._api("u", "t", sleep=lambda _n: None)
        assert len(calls) == 1


def test_api_gives_up_after_its_attempts_and_caps_the_backoff(monkeypatch):
    fake, calls = _flaky_get([http.client.RemoteDisconnected("x")] * 99)
    monkeypatch.setattr(gate, "_get", fake)
    naps = []
    with pytest.raises(http.client.RemoteDisconnected):
        gate._api("u", "t", sleep=naps.append, attempts=8, rand=lambda: 0.0)
    assert len(calls) == 8
    assert naps == [2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0]


def _wait(collector, **kw):
    return wait_and_evaluate("si4ai/repo-context-optimizer", "abc", "token", "pull_request",
                             timeout=kw.pop("timeout", 3300), interval=0, sleep=lambda _n: None,
                             now=kw.pop("now", lambda: 0), collector=collector)


def test_wait_survives_a_failed_poll_and_still_reports_the_jobs():
    expected_runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate(EXPECTED, 1)]
    jobs = [{"name": "pytest", "conclusion": "success", "status": "completed"}]
    seen = []

    def collector(repo, sha, token):
        seen.append(1)
        if len(seen) <= 2:
            raise http.client.RemoteDisconnected("Remote end closed connection without response")
        return expected_runs, jobs

    assert _wait(collector) == 0
    assert len(seen) == 3


def test_wait_still_fails_on_a_red_job_after_a_failed_poll():
    expected_runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate(EXPECTED, 1)]
    jobs = [{"name": "pytest", "conclusion": "failure", "status": "completed"}]
    seen = []

    def collector(repo, sha, token):
        seen.append(1)
        if len(seen) == 1:
            raise http.client.RemoteDisconnected("x")
        return expected_runs, jobs

    assert _wait(collector) == 1


def test_wait_fails_when_github_keeps_failing():
    seen = []

    def collector(repo, sha, token):
        seen.append(1)
        raise http.client.RemoteDisconnected("x")

    assert _wait(collector) == 1
    assert len(seen) == gate.MAX_POLL_ERRORS


def test_wait_a_good_poll_resets_the_error_count():
    expected_runs = [{"name": n, "status": "in_progress", "id": i} for i, n in enumerate(EXPECTED, 1)]
    done_runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate(EXPECTED, 1)]
    seq = ([None] * (gate.MAX_POLL_ERRORS - 1) + ["run"] + [None] * (gate.MAX_POLL_ERRORS - 1) + ["done"])

    def collector(repo, sha, token):
        step = seq.pop(0)
        if step is None:
            raise http.client.RemoteDisconnected("x")
        return (expected_runs if step == "run" else done_runs), []

    assert _wait(collector) == 0


def test_wait_does_not_retry_a_real_api_error():
    seen = []

    def collector(repo, sha, token):
        seen.append(1)
        raise urllib.error.HTTPError("u", 401, "bad credentials", {}, None)

    assert _wait(collector) == 1
    assert len(seen) == 1
def test_skipped_windows_job_does_not_fail_the_gate_off_main():
    """Card pull requests and queue runs into a release branch skip
    pytest_windows. A skip
    must not fail ci_gate. Into main, the job is required.
    """
    assert "pytest_windows" not in ADVISORY_JOBS
    assert "pytest_windows" in MAIN_EXPECTED_JOBS
    ok, bad, results = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "skipped"},
            {"name": "package", "conclusion": "skipped"},
        ],
        into_main=False,
    )
    assert ok and bad == []
    assert results["pytest_windows"] == "skipped"
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "failure"},
            {"name": "pytest_windows", "conclusion": "skipped"},
        ],
        into_main=False,
    )
    assert not ok and "pytest=failure" in bad


def test_into_main_gate_requires_a_green_windows_job():
    """On a pull request or merge group into main, a red, skipped, or
    missing Windows run fails ci_gate, and a green one does not.
    """
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "failure"},
        ],
        into_main=True,
    )
    assert not ok and "pytest_windows=failure" in bad
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "cancelled"},
        ],
        into_main=True,
    )
    assert not ok and "pytest_windows=cancelled" in bad
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "skipped"},
        ],
        into_main=True,
    )
    assert not ok and "pytest_windows=skipped" in bad
    ok, bad, _ = evaluate(
        [{"name": "pytest", "conclusion": "success"}],
        into_main=True,
    )
    assert not ok and "pytest_windows=missing" in bad
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "success"},
        ],
        into_main=True,
    )
    assert ok and bad == []


def test_pending_waits_for_a_running_windows_job():
    """While pytest_windows runs, the gate stays pending. A skipped one
    does not delay an event that is not into main; a missing one delays
    a merge into main."""
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    jobs = [
        {"name": "pytest", "status": "completed", "conclusion": "success"},
        {"name": "pytest_windows", "status": "in_progress", "conclusion": ""},
    ]
    assert pending("pull_request", runs, jobs, into_main=False) == ["job pytest_windows=in_progress"]
    jobs[1] = {"name": "pytest_windows", "status": "completed", "conclusion": "skipped"}
    assert pending("pull_request", runs, jobs, into_main=False) == []
    assert pending("pull_request", runs, [{"name": "pytest", "status": "completed", "conclusion": "success"}], into_main=True) == [
        "missing job pytest_windows"
    ]
    assert pending(
        "pull_request",
        runs,
        [
            {"name": "pytest", "status": "completed", "conclusion": "success"},
            {"name": "pytest_windows", "status": "completed", "conclusion": "success"},
        ],
        into_main=True,
    ) == []


def test_every_job_that_runs_is_in_the_signal_needs():
    """The signal job must run after every other job of its workflow, or
    the last finisher has no signal left to publish the gate."""
    import yaml
    for name in ("ci.yml", "hygiene_gate.yml", "pr_text.yml", "validator.yml"):
        jobs = yaml.safe_load(_workflow(name))["jobs"]
        signal = jobs["ci_gate_signal"]
        got = signal["needs"] if isinstance(signal["needs"], list) else [signal["needs"]]
        others = set(jobs) - set(SIGNAL_JOBS)
        assert others - set(got) == set(), name


def test_once_stays_pending_while_the_windows_job_runs_in_the_ci_run():
    """RCO #263 race: on 27bd1ce6 CI's signal saw every required job green,
    pytest_windows in_progress, and published success at 19:41:49Z; the
    queue merged at 19:42:16Z and pytest_windows ended at 19:51:09Z.
    This case uses merge_group without into_main, so a later skip is
    ok; an in-progress job still holds the gate.
    """
    runs = [{"name": "CI", "status": "in_progress", "id": 1},
            {"name": "hygiene_gate", "status": "completed", "id": 2},
            {"name": "Validator checks", "status": "completed", "id": 3}]
    jobs = [
        {"name": "select", "status": "completed", "conclusion": "success", "workflow": "CI"},
        {"name": "pytest", "status": "completed", "conclusion": "success", "workflow": "CI"},
        {"name": "package", "status": "completed", "conclusion": "success", "workflow": "CI"},
        {"name": "pytest_windows", "status": "in_progress", "conclusion": "", "workflow": "CI"},
        {"name": "ci_gate_signal", "status": "in_progress", "conclusion": "", "workflow": "CI"},
        {"name": "hygiene / hygiene_report", "status": "completed", "conclusion": "success",
         "workflow": "hygiene_gate"},
    ]
    published = []
    slept = []
    rc = _once(lambda *a: (runs, jobs), event="merge_group", into_main=False,
               publisher=lambda *a, **k: published.append(a), sleep=slept.append)
    assert rc == 0
    assert published == []
    assert slept == [SETTLE_SLEEP_S] * SETTLE_TRIES
    # A red Windows job is no longer advisory. If it ran on a non-main
    # event and failed, the gate fails at once.
    jobs[3] = dict(jobs[3], status="completed", conclusion="failure")
    rc = _once(lambda *a: (runs, jobs), event="merge_group", into_main=False,
               publisher=lambda *a, **k: published.append(a))
    assert rc == 1
    assert published[0][:2] == ("completed", "failure")
    # A skipped Windows job on a release-branch queue does not fail the gate.
    published.clear()
    jobs[3] = dict(jobs[3], status="completed", conclusion="skipped")
    rc = _once(lambda *a: (runs, jobs), event="merge_group", into_main=False,
               publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    assert published[0][:2] == ("completed", "success")


def _release_job(name, conclusion):
    return {"name": name, "conclusion": conclusion, "status": "completed", "workflow": RELEASE_WORKFLOW}


# main's push gate on 1c9bfe17 (card 1225 day): a superseded release run, everything else green
CANCELLED_RELEASE = [
    {"name": "pytest", "conclusion": "success", "status": "completed", "workflow": "CI"},
    {"name": "hygiene / hygiene_report", "conclusion": "success", "status": "completed", "workflow": "hygiene_gate"},
    _release_job("build", "cancelled"),
    _release_job("publish_pypi", "cancelled"),
    _release_job("publish_testpypi", "cancelled"),
]


def test_a_cancelled_release_run_does_not_fail_the_push_gate():
    ok, bad, results = evaluate(CANCELLED_RELEASE, "push")
    assert ok and bad == []
    assert results["build"] == "cancelled"  # still reported


def test_a_cancelled_release_job_still_fails_every_other_event():
    for event in ("pull_request", "merge_group", ""):
        ok, bad, _ = evaluate(CANCELLED_RELEASE, event)
        assert not ok and "build=cancelled" in bad, event


def test_only_cancelled_release_jobs_are_excused_on_push():
    failed = [*CANCELLED_RELEASE, _release_job("verify", "failure")]
    ok, bad, _ = evaluate(failed, "push")
    assert not ok and bad == ["verify=failure"]
    other = [*CANCELLED_RELEASE, {"name": "pytest_full", "conclusion": "cancelled", "status": "completed",
                                  "workflow": "CI"}]
    ok, bad, _ = evaluate(other, "push")
    assert not ok and bad == ["pytest_full=cancelled"]


def test_the_push_gate_passes_when_the_release_run_was_cancelled():
    runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate((*EXPECTED, RELEASE_WORKFLOW), 1)]
    for event, want in (("push", 0), ("merge_group", 1)):
        rc = wait_and_evaluate("si4ai/repo-context-optimizer", "abc", "token", event, timeout=1, interval=0,
                               sleep=lambda _n: None, now=lambda: 0, collector=lambda r, s, k: (runs, CANCELLED_RELEASE))
        assert rc == want, event


def _ghost_world(monkeypatch, ci_conclusion, ghost_conclusion):
    """Four expected runs, all completed; one CI job is a stuck ghost."""
    runs = [{"id": i, "name": n, "event": "merge_group", "status": "completed", "conclusion": "success",
             "created_at": "2026-12-04T12:15:00Z"} for i, n in enumerate(EXPECTED, 1)]
    runs[0]["conclusion"] = ci_conclusion
    monkeypatch.setattr(gate, "list_runs", lambda repo, sha, token: runs)

    def jobs(repo, run_id, token):
        out = [{"name": "pytest", "conclusion": "success", "status": "completed", "workflow": ""}]
        if run_id == 1:
            out.append({"name": "role_trailer_report", "conclusion": ghost_conclusion,
                        "status": "in_progress", "workflow": ""})
        return out

    monkeypatch.setattr(gate, "list_jobs", jobs)


def test_a_ghost_job_of_a_completed_run_is_not_pending(monkeypatch, capsys):
    _ghost_world(monkeypatch, "success", "success")
    runs, jobs = gate.collect("o/r", "sha", "t")
    assert pending("merge_group", runs, jobs) == []
    clock = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    rc = wait_and_evaluate("o/r", "sha", "t", "merge_group", sleep=sleep, now=lambda: clock[0])
    assert rc == 0 and sleeps == []
    assert "ci_gate ok" in capsys.readouterr().out


def test_a_ghost_job_with_no_conclusion_takes_the_run_conclusion(monkeypatch):
    _ghost_world(monkeypatch, "success", "")
    runs, jobs = gate.collect("o/r", "sha", "t")
    ghost = [j for j in jobs if j["name"] == "role_trailer_report"][0]
    assert (ghost["status"], ghost["conclusion"]) == ("completed", "success")


def test_a_ghost_job_of_a_failed_run_still_fails_the_gate(monkeypatch, capsys):
    _ghost_world(monkeypatch, "failure", "")
    clock = [0.0]

    def sleep(seconds):
        clock[0] += seconds

    rc = wait_and_evaluate("o/r", "sha", "t", "merge_group", sleep=sleep, now=lambda: clock[0])
    assert rc == 1
    assert "role_trailer_report=failure" in capsys.readouterr().out


def test_a_running_job_of_a_live_run_is_still_pending():
    run = {"status": "in_progress", "conclusion": ""}
    jobs = settle_jobs(run, [{"name": "pytest", "status": "in_progress", "conclusion": ""}])
    assert jobs[0]["status"] == "in_progress"
    assert pending("merge_group", [], jobs)[-1] == "job pytest=in_progress"


def _http(code, headers=None, body=""):
    exc = urllib.error.HTTPError("u", code, "Forbidden", headers or {}, None)
    exc.gate_body = body
    return exc


def test_a_permission_403_is_not_retried_and_says_why(monkeypatch, capsys):
    denied = _http(403, {"x-ratelimit-remaining": "4990"}, '{"message": "Resource not accessible by integration"}')
    assert not gate.rate_limited(denied)
    fake, calls = _flaky_get([denied])
    monkeypatch.setattr(gate, "_get", fake)
    rc = _wait(lambda repo, sha, token: (_ for _ in ()).throw(denied))
    assert rc == 1
    out = capsys.readouterr().out
    assert "status=403" in out and "x-ratelimit-remaining=4990" in out
    assert "Resource not accessible by integration" in out


def test_backoff_is_jittered_so_gates_do_not_wake_together(monkeypatch):
    runs = []
    for r in (0.0, 1.0):
        fake, calls = _flaky_get([http.client.RemoteDisconnected("x")])
        monkeypatch.setattr(gate, "_get", fake)
        naps = []
        gate._api("u", "t", sleep=naps.append, rand=lambda r=r: r)
        runs.append(naps[0])
    assert runs == [gate.API_BACKOFF, gate.API_BACKOFF * (1 + gate.JITTER)]


def test_a_poll_costs_one_request_until_a_run_finishes_and_jobs_are_fetched_once(monkeypatch):
    names = list(EXPECTED)
    live = [{"name": n, "status": "in_progress", "id": i, "updated_at": "t0"} for i, n in enumerate(names, 1)]
    done = [dict(r, status="completed", conclusion="success", updated_at="t1") for r in live]
    state = {"runs": live}
    requests = []
    monkeypatch.setattr(gate, "list_runs", lambda repo, sha, token: (requests.append("runs"), state["runs"])[1])
    monkeypatch.setattr(gate, "list_jobs", lambda repo, rid, token: (requests.append(rid), [
        {"name": "j%d" % rid, "conclusion": "success", "status": "completed", "workflow": ""}])[1])
    collector = gate.make_collector()
    for _ in range(3):
        collector("o/r", "sha", "t")
    assert requests == ["runs"] * 3
    state["runs"] = done
    for _ in range(3):
        runs, jobs = collector("o/r", "sha", "t")
    assert sorted(j["name"] for j in jobs) == ["j1", "j2", "j3", "j4"]
    assert requests.count("runs") == 6
    assert sorted(r for r in requests if r != "runs") == [1, 2, 3, 4]


def test_a_rerun_of_a_run_fetches_its_jobs_again(monkeypatch):
    run = {"name": "CI", "status": "completed", "conclusion": "failure", "id": 7, "run_attempt": 1, "updated_at": "a"}
    state = {"run": run}
    fetched = []
    monkeypatch.setattr(gate, "list_runs", lambda repo, sha, token: [state["run"]])
    monkeypatch.setattr(gate, "list_jobs", lambda repo, rid, token: (fetched.append(1), [
        {"name": "x", "conclusion": "failure", "status": "completed"}])[1])
    collector = gate.make_collector()
    collector("o/r", "s", "t")
    collector("o/r", "s", "t")
    state["run"] = dict(run, run_attempt=2, updated_at="b")
    collector("o/r", "s", "t")
    assert len(fetched) == 2


def test_get_keeps_the_body_and_headers_of_a_403():
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = b'{"message": "API rate limit exceeded"}'
            self.send_response(403)
            self.send_header("x-ratelimit-remaining", "0")
            self.send_header("x-ratelimit-reset", "2000")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError) as info:
            gate._get("http://127.0.0.1:%d/x" % server.server_port, "t")
    finally:
        server.shutdown()
    assert gate.rate_limited(info.value)
    assert "in 10s" in gate.rate_limit_message(info.value, now=lambda: 1990.0)
    assert "API rate limit exceeded" in gate.error_detail(info.value)


def test_a_rate_limit_is_not_retried_and_the_gate_goes_red_saying_so(monkeypatch, capsys):
    # the ci_gate 403s on #258, #264 and #268 said only "HTTP Error 403: Forbidden"
    limited = _http(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1796397500"},
                    '{"message": "API rate limit exceeded for installation"}')
    assert gate.rate_limited(limited) and not gate.transient(limited)
    fake, calls = _flaky_get([limited])
    monkeypatch.setattr(gate, "_get", fake)
    with pytest.raises(urllib.error.HTTPError):
        gate._api("u", "t", sleep=lambda _n: pytest.fail("a rate limit must not be waited out"))
    assert len(calls) == 1
    seen = []

    def collector(repo, sha, token):
        seen.append(1)
        raise limited

    assert _wait(collector) == 1
    assert len(seen) == 1
    out = capsys.readouterr().out
    assert "ci_gate failed: GitHub API rate limit exceeded; resets at 15:18:20 UTC" in out
    assert "07:18:20 PT" in out
    assert "x-ratelimit-remaining=0" in out


def test_a_429_with_retry_after_names_the_reset_and_a_message_only_403_is_a_rate_limit(monkeypatch):
    now = lambda: 1000.0  # noqa: E731
    assert "in 40s" in gate.rate_limit_message(_http(429, {"retry-after": "40"}), now=now)
    secondary = _http(403, {}, "You have exceeded a secondary rate limit.")
    assert gate.rate_limited(secondary)
    assert "no reset time" in gate.rate_limit_message(secondary, now=now)


def test_pacific_hms_uses_the_us_dst_rule():
    # 2026-12-04 15:18:20 UTC is 07:18:20 PT (standard, UTC-8)
    assert gate.pacific_hms(1796397500) == "07:18:20"
    # 2nd sunday of March 2026 is the 8th; DST starts at 10:00 UTC
    start = 1772964000  # 2026-03-08 10:00:00 UTC
    assert gate.pacific_hms(start - 1) == "01:59:59"
    assert gate.pacific_hms(start) == "03:00:00"
    # 1st sunday of November 2026 is the 1st; DST ends at 09:00 UTC
    end = 1793523600  # 2026-11-01 09:00:00 UTC
    assert gate.pacific_hms(end - 1) == "01:59:59"
    assert gate.pacific_hms(end) == "01:00:00"


def _once(collector, publisher=None, event="pull_request", sleep=None, **kw):
    return evaluate_once(
        "si4ai/repo-context-optimizer",
        "abc",
        "token",
        event,
        collector=collector,
        publisher=publisher,
        sleep=sleep or (lambda _n: pytest.fail("evaluate_once must not wait")),
        **kw,
    )


def test_once_exits_zero_without_sleeping_when_jobs_are_pending():
    expected_runs = [{"name": n, "status": "in_progress", "id": i} for i, n in enumerate(EXPECTED, 1)]
    published = []

    def collector(repo, sha, token):
        return expected_runs, []

    rc = _once(collector, publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    # No in_progress check run: an early signal job would leave it open for
    # good. The last workflow to finish publishes the result.
    assert published == []


def test_once_fails_at_once_on_a_red_job_even_if_others_are_pending():
    runs = [{"name": "CI", "status": "completed", "id": 1},
            {"name": "hygiene_gate", "status": "in_progress", "id": 2}]
    jobs = [{"name": "pytest", "conclusion": "failure", "status": "completed"}]
    published = []

    def collector(repo, sha, token):
        return runs, jobs

    rc = _once(collector, publisher=lambda *a, **k: published.append(a))
    assert rc == 1
    assert published[0][0] == "completed"
    assert published[0][1] == "failure"


def test_once_succeeds_when_every_expected_workflow_is_green():
    runs = [{"name": n, "status": "completed", "id": i} for i, n in enumerate(EXPECTED, 1)]
    jobs = [{"name": "pytest", "conclusion": "success", "status": "completed"},
            {"name": "spin", "conclusion": "skipped", "status": "completed"}]
    published = []

    def collector(repo, sha, token):
        return runs, jobs

    rc = _once(collector, publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    assert published[0][0] == "completed"
    assert published[0][1] == "success"


def test_once_fails_red_on_a_rate_limit_and_does_not_wait(monkeypatch, capsys):
    limited = _http(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1796397500"}, "API rate limit exceeded")
    seen = []
    published = []

    def collector(repo, sha, token):
        seen.append(1)
        raise limited

    rc = _once(collector, publisher=lambda *a, **k: published.append(a))
    assert rc == 1
    assert len(seen) == 1
    out = capsys.readouterr().out
    assert "GitHub API rate limit exceeded" in out
    assert published[0][0] == "completed"
    assert published[0][1] == "failure"


def test_pending_and_evaluate_ignore_the_signal_job():
    """The signal job is in_progress in the workflow that just called
    the gate. Waiting for itself would never finish."""
    assert "ci_gate_signal" in SIGNAL_JOBS
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    jobs = [
        {"name": "pytest", "status": "completed", "conclusion": "success"},
        {"name": "ci_gate_signal", "status": "in_progress", "conclusion": ""},
    ]
    assert pending("pull_request", runs, jobs) == []
    ok, bad, _ = evaluate(jobs)
    assert ok and bad == []
    ok, bad, _ = evaluate([{"name": "ci_gate_signal", "conclusion": "failure", "status": "completed"}])
    assert ok and bad == []


def test_once_succeeds_while_its_own_workflow_run_is_still_in_progress():
    """The signal job runs inside the workflow it reports on, so that run
    is in_progress. A gate that waits for run status would never finish."""
    runs = [{"name": "CI", "status": "in_progress", "id": 1},
            {"name": "hygiene_gate", "status": "in_progress", "id": 2},
            {"name": "Validator checks", "status": "completed", "id": 3},
            {"name": "pr_text", "status": "completed", "id": 4}]
    jobs = [
        {"name": "pytest", "conclusion": "success", "status": "completed", "workflow": "CI"},
        {"name": "ci_gate_signal", "conclusion": "", "status": "in_progress", "workflow": "CI"},
        {"name": "hygiene", "conclusion": "success", "status": "completed", "workflow": "hygiene_gate"},
        {"name": "ci_gate_signal", "conclusion": "", "status": "in_progress", "workflow": "hygiene_gate"},
    ]
    published = []
    rc = _once(lambda r, s, t: (runs, jobs), publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    assert published[0][:2] == ("completed", "success")


def test_once_stays_quiet_while_a_sibling_workflow_still_has_a_running_job():
    runs = [{"name": "CI", "status": "in_progress", "id": 1},
            {"name": "hygiene_gate", "status": "in_progress", "id": 2},
            {"name": "Validator checks", "status": "completed", "id": 3},
            {"name": "pr_text", "status": "completed", "id": 4}]
    jobs = [
        {"name": "pytest", "conclusion": "", "status": "queued", "workflow": "CI"},
        {"name": "ci_gate_signal", "conclusion": "", "status": "in_progress", "workflow": "CI"},
        {"name": "hygiene", "conclusion": "success", "status": "completed", "workflow": "hygiene_gate"},
        {"name": "ci_gate_signal", "conclusion": "", "status": "in_progress", "workflow": "hygiene_gate"},
    ]
    published = []
    rc = _once(lambda r, s, t: (runs, jobs), publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    assert published == []


def test_the_once_collector_reads_the_jobs_of_runs_still_in_flight(monkeypatch):
    seen = []
    monkeypatch.setattr(gate, "list_runs", lambda repo, sha, token: [
        {"id": 1, "name": "CI", "status": "in_progress", "event": "pull_request", "created_at": "t"}])
    monkeypatch.setattr(gate, "list_jobs", lambda repo, rid, token: seen.append(rid) or [])
    gate.make_collector(lazy=False)("r", "s", "t")
    assert seen == [1]


def test_the_published_ci_gate_check_is_not_one_of_the_jobs_it_judges():
    """A check run posted with the workflow token is listed as a job of a
    run on the same sha. A red ci_gate from an earlier signal job must not
    fail every later one."""
    assert "ci_gate" in gate.SKIP_JOBS
    runs = [{"name": n, "status": "completed"} for n in EXPECTED]
    jobs = [{"name": "pytest", "status": "completed", "conclusion": "success", "workflow": "CI"},
            {"name": "ci_gate", "status": "completed", "conclusion": "failure", "workflow": "Validator checks"}]
    ok, bad, _ = evaluate(jobs)
    assert ok and bad == []
    assert pending("pull_request", runs, [{"name": "ci_gate", "status": "in_progress", "conclusion": ""}]) == []


def _wave_world(monkeypatch):
    """One sha, three waves (RCO #294 at 4f760ce3): the merge group entry of
    #295 into release/0.2.2 (CI there skips Windows and the main-only jobs)
    and the pull request into main (CI there runs them)."""
    t = "2026-12-05T05:%02d:00Z"
    runs = []
    nid = [0]

    def add(name, event, minute):
        nid[0] += 1
        runs.append({"id": nid[0], "name": name, "event": event, "status": "completed",
                     "conclusion": "success", "created_at": t % minute})
        return nid[0]

    # GitHub lists runs newest first, so the older wave is read last and its
    # job conclusions overwrite the newer wave's in the gate's name->result map.
    pr = {n: add(n, "pull_request", 3) for n in ("CI", "hygiene_gate", "Validator checks", "pr_text")}
    mg = {n: add(n, "merge_group", 2) for n in ("CI", "hygiene_gate", "Validator checks")}
    by_run = {
        mg["CI"]: ("skipped", "skipped", "skipped"),
        pr["CI"]: ("success", "success", "success"),
    }

    def jobs(repo, run_id, token):
        win, ledger, full = by_run.get(run_id, ("success",) * 3)
        if run_id not in (mg["CI"], pr["CI"]):
            return [{"name": "other", "conclusion": "success", "status": "completed"}]
        return [{"name": "pytest", "conclusion": "success", "status": "completed"},
                {"name": "pytest_windows", "conclusion": win, "status": "completed"},
                {"name": "readme_ledger", "conclusion": ledger, "status": "completed"},
                {"name": "pytest_full", "conclusion": full, "status": "completed"}]

    monkeypatch.setattr(gate, "list_runs", lambda repo, sha, token: runs)
    monkeypatch.setattr(gate, "list_jobs", jobs)


def test_the_gate_reads_only_its_own_event_wave(monkeypatch):
    """The pull request wave into main has pytest_windows=success. The older
    merge group wave on the same sha has it skipped. The gate for the pull
    request must not read the merge group wave (it published
    'pytest_windows=skipped' and went red)."""
    _wave_world(monkeypatch)
    published = []
    rc = evaluate_once("o/r", "sha", "t", "pull_request", into_main=True,
                       publisher=lambda *a, **k: published.append(a))
    assert rc == 0
    assert published[0][:2] == ("completed", "success")
    runs, jobs = gate.collect("o/r", "sha", "t", event="pull_request")
    assert {r["event"] for r in runs} == {"pull_request"}
    assert {j["conclusion"] for j in jobs if j["name"] == "pytest_windows"} == {"success"}


def test_the_merge_group_gate_ignores_the_pull_request_wave(monkeypatch):
    """The other way round: a merge group into release needs no Windows, and
    the pull request wave's results do not count for it."""
    _wave_world(monkeypatch)
    runs, jobs = gate.collect("o/r", "sha", "t", event="merge_group")
    assert {r["event"] for r in runs} == {"merge_group"}
    ok, bad, _ = evaluate(jobs, "merge_group", into_main=False)
    assert ok and bad == []


def test_the_old_gate_mixed_the_waves(monkeypatch):
    """Without the event filter the same data is red: the repro."""
    _wave_world(monkeypatch)
    runs, jobs = gate.collect("o/r", "sha", "t")
    ok, bad, _ = evaluate(jobs, "pull_request", into_main=True)
    assert not ok and "pytest_windows=skipped" in bad


def test_into_main_gate_waits_instead_of_failing_while_windows_has_not_started():
    """RCO #294 at bb1fcd9f: the hygiene_gate and pr_text signal jobs ran
    while CI (pull request into main) had not started pytest_windows. They
    published 'pytest_windows=missing' and 'pytest_windows=in_progress' red.
    An unfinished or unregistered main-expected job is pending, not bad."""
    runs = [{"name": "CI", "status": "in_progress", "id": 1, "event": "pull_request"},
            {"name": "hygiene_gate", "status": "in_progress", "id": 2, "event": "pull_request"},
            {"name": "Validator checks", "status": "completed", "id": 3, "event": "pull_request"},
            {"name": "pr_text", "status": "completed", "id": 4, "event": "pull_request"}]
    jobs = [{"name": "pytest", "conclusion": "success", "status": "completed", "workflow": "CI"},
            {"name": "hygiene", "conclusion": "success", "status": "completed", "workflow": "hygiene_gate"},
            {"name": "ci_gate_signal", "conclusion": "", "status": "in_progress", "workflow": "hygiene_gate"}]
    # CI lists its jobs as their needs finish: select is still running, and
    # pytest_windows is not registered yet (or is running).
    running = {"name": "select", "conclusion": "", "status": "in_progress", "workflow": "CI"}
    # Missing job: the settle retry does not fire, and the gate waits.
    published, slept = [], []
    rc = _once(lambda *a: (runs, jobs + [running]), into_main=True,
               publisher=lambda *a, **k: published.append(a), sleep=slept.append)
    assert rc == 0 and published == [] and slept == []
    # A registered in_progress Windows job looks like API lag (one to three
    # in_progress jobs), so the last-signal retry may sleep, then still wait.
    published, slept = [], []
    windows = [running, {"name": "pytest_windows", "conclusion": "", "status": "in_progress",
                         "workflow": "CI"}]
    rc = _once(lambda *a: (runs, jobs + windows), into_main=True,
               publisher=lambda *a, **k: published.append(a), sleep=slept.append)
    assert rc == 0 and published == []
    assert slept == [SETTLE_SLEEP_S] * SETTLE_TRIES
    # once every run is finished, a Windows job that never appeared is red
    done = [dict(r, status="completed") for r in runs]
    published = []
    rc = _once(lambda *a: (done, jobs), into_main=True, publisher=lambda *a, **k: published.append(a))
    assert rc == 1 and "pytest_windows=missing" in published[0][2]
    # and a skipped one is red at once, finished or not
    skipped = [{"name": "pytest_windows", "conclusion": "skipped", "status": "completed", "workflow": "CI"}]
    published = []
    rc = _once(lambda *a: (runs, jobs + skipped), into_main=True, publisher=lambda *a, **k: published.append(a))
    assert rc == 1 and "pytest_windows=skipped" in published[0][2]

def _merge_group_last_signal_jobs(pytest_no_sql_status, pytest_no_sql_conclusion):
    runs = [
        {"name": "CI", "status": "in_progress", "id": 1},
        {"name": "hygiene_gate", "status": "completed", "id": 2},
        {"name": "Validator checks", "status": "completed", "id": 3},
    ]
    jobs = [
        {"name": "pytest_no_sql", "status": pytest_no_sql_status,
         "conclusion": pytest_no_sql_conclusion, "workflow": "CI"},
        {"name": "pytest", "status": "completed", "conclusion": "success", "workflow": "CI"},
        {"name": "ci_gate_signal", "status": "in_progress", "conclusion": "", "workflow": "CI"},
        {"name": "hygiene / hygiene_report", "status": "completed",
         "conclusion": "success", "workflow": "hygiene_gate"},
        {"name": "validator_pass", "status": "completed", "conclusion": "skipped",
         "workflow": "Validator checks"},
    ]
    return runs, jobs


def test_pending_treats_a_job_with_a_conclusion_as_finished():
    """The jobs API can leave status=in_progress after conclusion is set."""
    runs, jobs = _merge_group_last_signal_jobs("in_progress", "success")
    assert pending("merge_group", finished_runs(runs, jobs), jobs) == []


def test_the_last_signal_completes_the_check_after_a_just_finished_job_settles():
    """Reproduce the mill #587 merge-queue stall.

    On that merge_group head, pytest_no_sql completed at 05:45:05Z and
    ci_gate_signal started at 05:45:06Z (needs already green). The last
    signal still saw the job as in_progress at 05:45:09Z and exited
    without publishing success. No later signal ran.
    """
    published = []
    seen = []
    slept = []

    def collector(repo, sha, token):
        seen.append(1)
        if len(seen) == 1:
            return _merge_group_last_signal_jobs("in_progress", "")
        return _merge_group_last_signal_jobs("completed", "success")

    rc = evaluate_once(
        "si4ai/repo-context-optimizer",
        "71c053af",
        "token",
        "merge_group",
        collector=collector,
        publisher=lambda *a, **k: published.append(a),
        sleep=slept.append,
        into_main=False,
    )
    assert rc == 0
    assert len(seen) == 2
    assert slept == [SETTLE_SLEEP_S]
    assert published == [("completed", "success", "ci_gate ok")]


def test_the_last_signal_gives_up_after_bounded_settle_tries():
    published = []
    seen = []
    slept = []

    def collector(repo, sha, token):
        seen.append(1)
        return _merge_group_last_signal_jobs("in_progress", "")

    rc = evaluate_once(
        "si4ai/repo-context-optimizer",
        "71c053af",
        "token",
        "merge_group",
        collector=collector,
        publisher=lambda *a, **k: published.append(a),
        sleep=slept.append,
        into_main=False,
    )
    assert rc == 0
    assert len(seen) == SETTLE_TRIES + 1
    assert slept == [SETTLE_SLEEP_S] * SETTLE_TRIES
    # Publish nothing: a check left in_progress would never close.
    assert published == []


def test_once_does_not_sleep_while_other_jobs_are_still_running():
    assert not lagging_unfinished(
        ["run CI=in_progress", "run hygiene_gate=in_progress",
         "job select=in_progress", "job pytest=in_progress",
         "job package=in_progress", "job hygiene / hygiene_report=in_progress"]
    )
