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
import random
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
# A 403 is real unless it is a rate limit (see rate_limited).
RETRY_STATUS = {429, 500, 502, 503, 504}
API_ATTEMPTS = 6
API_BACKOFF = 2.0
API_BACKOFF_MAX = 30.0
# Added to every sleep as a random share of it, so gates that started
# together do not wake and poll together.
JITTER = 0.5
# A rate-limited call sleeps for Retry-After or until x-ratelimit-reset
# (or RATE_DEFAULT_WAIT when neither is sent), at most RATE_WAIT_MAX each
# time and RATE_WAIT_BUDGET in all; waiting does not use up API_ATTEMPTS.
RATE_DEFAULT_WAIT = 60.0
RATE_WAIT_MAX = 300.0
RATE_WAIT_BUDGET = 900.0
# Poll rounds in a row that may fail after the per-call retries are spent
# before the gate gives up; one good poll resets the count.
MAX_POLL_ERRORS = 5
# The workflow token gets about 1000 requests an hour for the whole repo,
# shared by every gate that is waiting. Each poll is one request, so a
# slow poll keeps a dozen waiting gates under that.
POLL_INTERVAL = 90


def _header(exc: BaseException, name: str) -> str:
    headers = getattr(exc, "headers", None)
    if not headers:
        return ""
    for key in (name, name.lower(), name.title()):
        try:
            value = headers.get(key)
        except Exception:  # noqa: BLE001 - odd header containers
            value = None
        if value is not None:
            return str(value).strip()
    return ""


def rate_limited(exc: BaseException) -> bool:
    """A 429, or a 403 that GitHub sent for a rate limit.

    A rate-limit 403 carries x-ratelimit-remaining: 0 or Retry-After or a
    message that says "rate limit". A 403 for a missing permission
    ("Resource not accessible by integration") has none of these and stays
    a real failure."""
    if not isinstance(exc, urllib.error.HTTPError):
        return False
    if exc.code == 429:
        return True
    if exc.code != 403:
        return False
    body = str(getattr(exc, "gate_body", "") or "").lower()
    return (
        _header(exc, "x-ratelimit-remaining") == "0"
        or bool(_header(exc, "retry-after"))
        or "rate limit" in body
    )


def rate_limit_wait(exc: BaseException, now=time.time) -> float:
    """Seconds GitHub asks us to wait: Retry-After, else until the reset."""
    after = _header(exc, "retry-after")
    if after:
        try:
            return max(0.0, float(after))
        except ValueError:
            pass
    reset = _header(exc, "x-ratelimit-reset")
    if reset:
        try:
            return max(0.0, float(reset) - now()) + 1.0
        except ValueError:
            pass
    return RATE_DEFAULT_WAIT


def error_detail(exc: BaseException) -> str:
    """What GitHub said: status, message and the rate-limit headers.

    A bare "HTTP Error 403: Forbidden" cannot tell a rate limit from a
    missing permission, so every logged API failure carries this."""
    if not isinstance(exc, urllib.error.HTTPError):
        return ""
    parts = ["status=%d" % exc.code]
    for name in ("x-ratelimit-resource", "x-ratelimit-limit", "x-ratelimit-remaining",
                 "x-ratelimit-reset", "retry-after", "x-github-request-id"):
        value = _header(exc, name)
        if value:
            parts.append("%s=%s" % (name, value))
    body = " ".join(str(getattr(exc, "gate_body", "") or "").split())[:300]
    if body:
        parts.append("body=%s" % body)
    return " ".join(parts)


def transient(exc: BaseException) -> bool:
    """A connection drop, timeout, GitHub 5xx or a rate limit: worth another try.

    RemoteDisconnected, a reset, a refused or timed-out socket and a
    URLError wrapping any of them are transient; a 429 or a rate-limit 403
    is too. A 401, a permission 403, a 404 or a malformed answer is not."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in RETRY_STATUS or rate_limited(exc)
    if isinstance(exc, urllib.error.URLError):
        return True
    return isinstance(exc, (http.client.HTTPException, ConnectionError, socket.timeout, TimeoutError))


def _api(
    url: str,
    token: str,
    sleep=time.sleep,
    attempts: int = API_ATTEMPTS,
    rand=random.random,
    now=time.time,
) -> dict | list:
    """GET url as json; retry transient failures with jittered exponential
    backoff, and a rate limit after the wait GitHub asked for."""
    delay = API_BACKOFF
    failures = 0
    rate_slept = 0.0
    while True:
        try:
            return _get(url, token)
        except Exception as exc:  # noqa: BLE001 - only transient ones are retried
            if not transient(exc):
                raise
            detail = error_detail(exc)
            if rate_limited(exc):
                wait = rate_limit_wait(exc, now)
                wait = min(wait + rand() * JITTER * wait, RATE_WAIT_MAX)
                if rate_slept + wait > RATE_WAIT_BUDGET:
                    raise
                print("ci_gate: rate limited (%s), waiting %.0fs" % (detail, wait), flush=True)
                rate_slept += wait
                sleep(wait)
                continue
            failures += 1
            if failures >= attempts:
                raise
            wait = delay + rand() * JITTER * delay
            print(
                "ci_gate: %s on attempt %d of %d, retrying in %.0fs %s"
                % (type(exc).__name__, failures, attempts, wait, detail),
                flush=True,
            )
            sleep(wait)
            delay = min(delay * 2, API_BACKOFF_MAX)


def _get(url: str, token: str) -> dict | list:
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "accept": "application/vnd.github+json",
            "User-Agent": "rco-ci-gate",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        try:
            exc.gate_body = exc.read().decode("utf-8", "replace")[:2000]  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - the body is only for the log
            exc.gate_body = ""  # type: ignore[attr-defined]
        raise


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


def collect(repo: str, sha: str, token: str, cache: dict | None = None, lazy: bool = False) -> tuple[list[dict], list[dict]]:
    """Return (other_runs, other_jobs) excluding this workflow; the newest
    run of each workflow and event only (see latest_runs).

    lazy skips the jobs of a run that has not finished: the gate waits for
    the run anyway, so they cannot change its answer, and each one costs a
    request. cache keeps the jobs of finished runs so they are fetched once."""
    runs = []
    for run in latest_runs(list_runs(repo, sha, token)):
        name = run.get("name") or ""
        if name == SELF_WORKFLOW:
            continue
        runs.append(run)
    jobs = []
    for run in runs:
        done = (run.get("status") or "").lower() == "completed"
        if lazy and not done:
            continue
        key = (int(run["id"]), run.get("run_attempt"), run.get("updated_at"))
        if cache is not None and done and key in cache:
            fetched = cache[key]
        else:
            fetched = settle_jobs(run, list_jobs(repo, int(run["id"]), token))
            for job in fetched:
                job["workflow"] = run.get("name") or ""
            if cache is not None and done:
                cache[key] = fetched
        jobs.extend(fetched)
    return runs, jobs


def make_collector():
    """A collect that polls with one request while runs are in flight and
    fetches the jobs of each finished run once."""
    cache: dict = {}

    def collector(repo: str, sha: str, token: str):
        return collect(repo, sha, token, cache=cache, lazy=True)

    return collector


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
    interval: float = POLL_INTERVAL,
    sleep=time.sleep,
    now=time.time,
    collector=None,
    rand=random.random,
) -> int:
    if collector is None:
        collector = make_collector()
    deadline = now() + timeout
    nap = lambda: sleep(interval + rand() * JITTER * interval)  # noqa: E731
    last = None
    errors = 0
    while True:
        try:
            runs, jobs = collector(repo, sha, token)
        except Exception as exc:  # noqa: BLE001 - only transient ones are survived
            errors += 1
            if not transient(exc) or errors >= MAX_POLL_ERRORS:
                print("ci_gate failed: GitHub API error: %s: %s %s"
                      % (type(exc).__name__, exc, error_detail(exc)))
                return 1
            print("ci_gate: poll %d of %d failed (%s: %s %s); polling again"
                  % (errors, MAX_POLL_ERRORS, type(exc).__name__, exc, error_detail(exc)), flush=True)
            if now() >= deadline:
                print("ci_gate failed: timed out after GitHub API errors")
                return 1
            nap()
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
        nap()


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
