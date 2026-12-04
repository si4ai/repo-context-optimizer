#!/usr/bin/env python3
"""ci_gate: all other jobs on this sha are success or skipped.

A needed job that is failure or cancelled fails the gate. Jobs that
never run (path or event selection) show as skipped and are ok.
Advisory jobs (ADVISORY_JOBS) may be red or still running; they never
fail the gate and the waiter does not block on them.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

# Workflows that must finish on a pull_request before the gate decides.
# pr_text does not run on push or merge_group (no pull_request event).
# release.yml is tag-only. This workflow is excluded.
EXPECTED = ("CI", "hygiene_gate", "Validator checks", "pr_text")
SELF_WORKFLOW = "ci_gate"
OK = {"success", "skipped"}
BAD = {"failure", "cancelled", "startup_failure", "timed_out", "action_required"}
# Card 1225: not a required check until the job is green and stable.
ADVISORY_JOBS = ("pytest_windows",)
# A tag on a main commit starts the release workflow on that same sha. A
# newer release run for the tag supersedes one in flight and its jobs end
# cancelled; that says nothing about the tests, so on a push a cancelled
# job of this workflow does not fail the gate. A failed one still does.
RELEASE_WORKFLOW = "release"


def evaluate(jobs: list[dict], event: str = "") -> tuple[bool, list[str], dict[str, str]]:
    """Return (ok, bad labels, name->conclusion) for completed jobs.

    jobs is a list of {name, conclusion, status, workflow?} dicts for
    this sha, already excluding this gate. In-progress jobs are not
    ok or bad yet; the waiter treats them as not done. event is the
    event the gate runs for (see RELEASE_WORKFLOW).
    """
    results: dict[str, str] = {}
    bad: list[str] = []
    for job in jobs:
        name = job["name"]
        conclusion = (job.get("conclusion") or "").lower()
        results[name] = conclusion or (job.get("status") or "")
        if name in ADVISORY_JOBS:
            continue
        if event == "push" and job.get("workflow") == RELEASE_WORKFLOW and conclusion == "cancelled":
            continue
        if conclusion in BAD:
            bad.append(f"{name}={conclusion}")
        elif conclusion and conclusion not in OK:
            bad.append(f"{name}={conclusion}")
    return (not bad, bad, results)


# GitHub answers these with a retryable failure; any other 4xx is real.
RETRY_STATUS = {429, 500, 502, 503, 504}
API_ATTEMPTS = 6
API_BACKOFF = 2.0
API_BACKOFF_MAX = 30.0
# Poll rounds in a row that may fail after the per-call retries are spent
# before the gate gives up; one good poll resets the count.
MAX_POLL_ERRORS = 5


def transient(exc: BaseException) -> bool:
    """A connection drop, timeout or GitHub 5xx/429: worth another try.

    RemoteDisconnected, a reset, a refused or timed-out socket and a
    URLError wrapping any of them are transient; a 401, 403, 404 or a
    malformed answer is not."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in RETRY_STATUS
    if isinstance(exc, urllib.error.URLError):
        return True
    return isinstance(exc, (http.client.HTTPException, ConnectionError, socket.timeout, TimeoutError))


def _api(url: str, token: str, sleep=time.sleep, attempts: int = API_ATTEMPTS) -> dict | list:
    """GET url as json; retry transient failures with exponential backoff."""
    delay = API_BACKOFF
    for attempt in range(1, attempts + 1):
        try:
            return _get(url, token)
        except Exception as exc:  # noqa: BLE001 - only transient ones are retried
            if not transient(exc) or attempt == attempts:
                raise
            print(
                "ci_gate: %s on attempt %d of %d, retrying in %.0fs"
                % (type(exc).__name__, attempt, attempts, delay),
                flush=True,
            )
            sleep(delay)
            delay = min(delay * 2, API_BACKOFF_MAX)
    raise AssertionError("unreachable")


def _get(url: str, token: str) -> dict | list:
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "accept": "application/vnd.github+json",
            "User-Agent": "rco-ci-gate",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def list_runs(repo: str, sha: str, token: str) -> list[dict]:
    q = urllib.parse.urlencode({"head_sha": sha, "per_page": 100})
    data = _api(f"https://api.github.com/repos/{repo}/actions/runs?{q}", token)
    return list(data.get("workflow_runs") or [])


def list_jobs(repo: str, run_id: int, token: str) -> list[dict]:
    data = _api(
        f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100",
        token,
    )
    out = []
    for job in data.get("jobs") or []:
        out.append(
            {
                "name": job.get("name") or "",
                "conclusion": job.get("conclusion") or "",
                "status": job.get("status") or "",
                "workflow": "",
            }
        )
    return out


def latest_runs(runs: list[dict]) -> list[dict]:
    """The newest run of each workflow and event on this sha.

    Editing a PR body starts a new pr_text run and its concurrency group
    cancels the one in flight; the cancelled run stays listed for the sha.
    Only the run that superseded it says how that workflow went."""
    newest: dict[tuple[str, str], dict] = {}
    for run in runs:
        key = (run.get("name") or "", run.get("event") or "")
        seen = newest.get(key)
        if seen is None or (run.get("created_at") or "", int(run.get("id") or 0)) > \
                (seen.get("created_at") or "", int(seen.get("id") or 0)):
            newest[key] = run
    return [r for r in runs if newest.get((r.get("name") or "", r.get("event") or "")) is r]


def settle_jobs(run: dict, jobs: list[dict]) -> list[dict]:
    """Let a finished run's own status and conclusion win over its jobs.

    GitHub sometimes leaves a job of a completed run stuck at in_progress
    (a ghost job), with a conclusion that is empty or already set. The run
    is final, so such a job is final too: it keeps a conclusion it has and
    otherwise takes the run's. A bad run conclusion then still fails the
    gate, and a job that really is running in a live run is left alone."""
    if (run.get("status") or "").lower() != "completed":
        return jobs
    conclusion = (run.get("conclusion") or "").lower()
    for job in jobs:
        if (job.get("status") or "").lower() != "completed":
            job["status"] = "completed"
            job["conclusion"] = job.get("conclusion") or conclusion
    return jobs


def collect(repo: str, sha: str, token: str) -> tuple[list[dict], list[dict]]:
    """Return (other_runs, other_jobs) excluding this workflow; the newest
    run of each workflow and event only (see latest_runs)."""
    runs = []
    for run in latest_runs(list_runs(repo, sha, token)):
        name = run.get("name") or ""
        if name == SELF_WORKFLOW:
            continue
        runs.append(run)
    jobs = []
    for run in runs:
        for job in settle_jobs(run, list_jobs(repo, int(run["id"]), token)):
            job["workflow"] = run.get("name") or ""
            jobs.append(job)
    return runs, jobs


def pending(event: str, runs: list[dict], jobs: list[dict]) -> list[str]:
    """Why the gate should keep waiting."""
    reasons = []
    have = {(run.get("name") or "") for run in runs}
    expected = list(EXPECTED)
    if event in ("push", "merge_group"):
        expected = [n for n in expected if n != "pr_text"]
    for name in expected:
        if name not in have:
            reasons.append(f"missing workflow {name}")
    for run in runs:
        name = run.get("name") or ""
        if name not in EXPECTED and name != SELF_WORKFLOW:
            # unexpected workflows (release, dependabot, and the like)
            # unless they are still running; then wait so we don't
            # miss a red job that started late.
            if run.get("status") not in ("completed",):
                reasons.append(f"run {name}={run.get('status')}")
            continue
        if run.get("status") not in ("completed",):
            reasons.append(f"run {name}={run.get('status')}")
    for job in jobs:
        if (job.get("name") or "") in ADVISORY_JOBS:
            continue
        status = (job.get("status") or "").lower()
        if status and status != "completed":
            reasons.append(f"job {job.get('name')}={status}")
    return reasons


def wait_and_evaluate(
    repo: str,
    sha: str,
    token: str,
    event: str,
    timeout: int = 3300,
    interval: int = 20,
    sleep=time.sleep,
    now=time.time,
    collector=collect,
) -> int:
    deadline = now() + timeout
    last = None
    errors = 0
    while True:
        try:
            runs, jobs = collector(repo, sha, token)
        except Exception as exc:  # noqa: BLE001 - only transient ones are survived
            errors += 1
            if not transient(exc) or errors >= MAX_POLL_ERRORS:
                print("ci_gate failed: GitHub API error: %s: %s" % (type(exc).__name__, exc))
                return 1
            print("ci_gate: poll %d of %d failed (%s: %s); polling again"
                  % (errors, MAX_POLL_ERRORS, type(exc).__name__, exc), flush=True)
            if now() >= deadline:
                print("ci_gate failed: timed out after GitHub API errors")
                return 1
            sleep(interval)
            continue
        errors = 0
        reasons = pending(event, runs, jobs)
        if not reasons:
            ok, bad, results = evaluate(jobs, event)
            print("ci_gate jobs:", json.dumps(results, sort_keys=True))
            if not ok:
                print("ci_gate failed:", ", ".join(bad))
                return 1
            print("ci_gate ok")
            return 0
        msg = "waiting: " + "; ".join(reasons)
        if msg != last:
            print(msg, flush=True)
            last = msg
        if now() >= deadline:
            print("ci_gate failed: timed out;", msg)
            return 1
        sleep(interval)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--sha", default=os.environ.get("HEAD_SHA") or os.environ.get("GITHUB_SHA", ""))
    ap.add_argument("--event", default=os.environ.get("EVENT_NAME", "pull_request"))
    ap.add_argument("--token", default=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", ""))
    args = ap.parse_args(argv)
    if not args.wait:
        ap.error("pass --wait")
    if not (args.repo and args.sha and args.token):
        print("ci_gate failed: repo, sha, and token are required", file=sys.stderr)
        return 2
    return wait_and_evaluate(args.repo, args.sha, args.token, args.event)


if __name__ == "__main__":
    sys.exit(main())
