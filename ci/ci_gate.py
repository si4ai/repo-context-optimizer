#!/usr/bin/env python3
"""ci_gate: all other jobs on this sha are success or skipped.

A needed job that is failure or cancelled fails the gate. Jobs that
never run (path or event selection) show as skipped and are ok, except
on a pull request or merge group into main, where MAIN_EXPECTED_JOBS
must run and succeed. The gate still waits for every job that runs, so
it never goes green while a workflow on the sha is still running. The
signal jobs (SIGNAL_JOBS) publish this result and are ignored so the
gate does not wait on itself.

The production entry is --once: one API pass, then exit. A red job or
a rate limit fails at once. If other workflows are still running the
process exits 0 after publishing the required check as in_progress so
it does not hold a runner.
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
from pathlib import Path

# ci/test_select.py defines when an event targets main.
# python3 ci/ci_gate.py puts ci/ on the path; tests put the repo root on it.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
try:
    from ci.test_select import targets_main
except ImportError:  # pragma: no cover - script invocation from ci/
    from test_select import targets_main

# Workflows that must finish on a pull_request before the gate decides.
# pr_text does not run on push or merge_group (no pull_request event).
# release.yml is tag-only. This workflow is excluded.
EXPECTED = ("CI", "hygiene_gate", "Validator checks", "pr_text")
SELF_WORKFLOW = "ci_gate"
# Final jobs that publish this gate. They are in_progress in the
# workflow that just called us; waiting for them would never finish.
SIGNAL_JOBS = ("ci_gate_signal",)
OK = {"success", "skipped"}
BAD = {"failure", "cancelled", "startup_failure", "timed_out", "action_required"}
# Jobs that may be red without failing the gate. Empty: pytest_windows
# is required on every merge into main and must not run into release/*.
ADVISORY_JOBS = ()
# On a pull request or merge group into main these jobs must be present
# and successful. A skip or a miss fails the gate. Other events do not
# expect them (a skip is ok).
MAIN_EXPECTED_JOBS = ("pytest_windows",)
# The check this gate publishes is listed as a job on the same sha; it
# must not be judged by the next pass.
SKIP_JOBS = frozenset(ADVISORY_JOBS + SIGNAL_JOBS + (SELF_WORKFLOW,))
# Jobs the gate does not wait for: only itself. A job that still runs
# keeps the gate pending (RCO #263 merged at 19:42Z while
# pytest_windows ran until 19:51Z).
NO_WAIT_JOBS = frozenset(SIGNAL_JOBS + (SELF_WORKFLOW,))
# When the last signal starts, the jobs API can still list a just-finished
# needed job as in_progress. A few short retries ride that lag out so the
# required check is not left unpublished, with no later signal to complete it.
SETTLE_TRIES = 6
SETTLE_SLEEP_S = 5
# A tag on a main commit starts the release workflow on that same sha. A
# newer release run for the tag supersedes one in flight and its jobs end
# cancelled; that says nothing about the tests, so on a push a cancelled
# job of this workflow does not fail the gate. A failed one still does.
RELEASE_WORKFLOW = "release"


def evaluate(jobs: list[dict], event: str = "", into_main: bool = False,
             settled: bool = True) -> tuple[bool, list[str], dict[str, str]]:
    """Return (ok, bad labels, name->conclusion) for completed jobs.

    jobs is a list of {name, conclusion, status, workflow?} dicts for
    this sha, already excluding this gate. In-progress jobs are not
    ok or bad yet; the waiter treats them as not done. event is the
    event the gate runs for (see RELEASE_WORKFLOW). into_main is a
    pull request or merge group that targets main, where
    MAIN_EXPECTED_JOBS must be present and successful. settled is false
    while a workflow on the sha is still running or has not registered: a
    main-expected job that is missing or has no conclusion yet is then
    left to pending() instead of failing the gate early (a faster
    workflow's signal job ran before CI had started Windows and published
    pytest_windows=missing; RCO #294).
    """
    results: dict[str, str] = {}
    bad: list[str] = []
    for job in jobs:
        name = job["name"]
        conclusion = (job.get("conclusion") or "").lower()
        results[name] = conclusion or (job.get("status") or "")
        if name in SKIP_JOBS:
            continue
        if event == "push" and job.get("workflow") == RELEASE_WORKFLOW and conclusion == "cancelled":
            continue
        if conclusion in BAD:
            bad.append(f"{name}={conclusion}")
        elif conclusion and conclusion not in OK:
            bad.append(f"{name}={conclusion}")
    if into_main:
        have = {job["name"] for job in jobs}
        for name in MAIN_EXPECTED_JOBS:
            if name not in have:
                if settled:
                    bad.append(f"{name}=missing")
            elif results.get(name) != "success":
                if not settled and not any((j.get("conclusion") or "") for j in jobs if j["name"] == name):
                    continue
                label = f"{name}={results.get(name)}"
                if label not in bad:
                    bad.append(label)
    return (not bad, bad, results)


# GitHub answers these with a retryable failure; any other 4xx is real.
# A rate limit (429, or a 403 that says so) is deliberately not retried:
# the gate goes red and says so, because a red gate is how an exhausted
# budget gets noticed. The fix for it is fewer requests (POLL_INTERVAL).
RETRY_STATUS = {500, 502, 503, 504}
API_ATTEMPTS = 6
API_BACKOFF = 2.0
API_BACKOFF_MAX = 30.0
# Added to every sleep as a random share of it, so gates that started
# together do not wake and poll together.
JITTER = 0.5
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


def rate_limit_message(exc: BaseException, now=time.time) -> str:
    """One plain sentence for a rate-limit failure, with the reset time."""
    at = None
    reset = _header(exc, "x-ratelimit-reset")
    after = _header(exc, "retry-after")
    try:
        if reset:
            at = float(reset)
        elif after:
            at = now() + float(after)
    except ValueError:
        at = None
    if at is None:
        return "GitHub API rate limit exceeded (no reset time sent)"
    utc = time.strftime("%H:%M:%S", time.gmtime(at))
    text = "GitHub API rate limit exceeded; resets at %s UTC (in %ds)" % (utc, max(0, int(at - now())))
    text += ", %s PT" % pacific_hms(at)
    return text


def _nth_weekday(year: int, month: int, weekday: int, n: int):
    """The n-th weekday (0 is monday) of month in year, at midnight."""
    from datetime import date

    first = date(year, month, 1)
    day = 1 + (weekday - first.weekday()) % 7 + 7 * (n - 1)
    return date(year, month, day)


def pacific_hms(at: float) -> str:
    """HH:MM:SS in PT for a unix timestamp.

    Computed from the US DST rule (2nd sunday of March 10:00 UTC to 1st
    sunday of November 09:00 UTC) so a runner with no zone database still
    prints the reset time in PT. Windows CI has no tzdata.
    """
    from datetime import datetime, timedelta, timezone

    utc = datetime.fromtimestamp(at, timezone.utc)
    year = utc.year
    start = datetime.combine(_nth_weekday(year, 3, 6, 2), datetime.min.time(), tzinfo=timezone.utc)
    start = start + timedelta(hours=10)
    end = datetime.combine(_nth_weekday(year, 11, 6, 1), datetime.min.time(), tzinfo=timezone.utc)
    end = end + timedelta(hours=9)
    offset = timedelta(hours=-7) if start <= utc < end else timedelta(hours=-8)
    return (utc + offset).strftime("%H:%M:%S")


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
    """A connection drop, timeout or GitHub 5xx: worth another try.

    RemoteDisconnected, a reset, a refused or timed-out socket and a
    URLError wrapping any of them are transient. A rate limit, a 401, a
    permission 403, a 404 or a malformed answer is not."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in RETRY_STATUS
    if isinstance(exc, urllib.error.URLError):
        return True
    return isinstance(exc, (http.client.HTTPException, ConnectionError, socket.timeout, TimeoutError))


def _api(
    url: str,
    token: str,
    sleep=time.sleep,
    attempts: int = API_ATTEMPTS,
    rand=random.random,
) -> dict | list:
    """GET url as json; retry transient failures with jittered exponential
    backoff. A rate limit is raised at once."""
    delay = API_BACKOFF
    failures = 0
    while True:
        try:
            return _get(url, token)
        except Exception as exc:  # noqa: BLE001 - only transient ones are retried
            if not transient(exc):
                raise
            failures += 1
            if failures >= attempts:
                raise
            wait = delay + rand() * JITTER * delay
            print(
                "ci_gate: %s on attempt %d of %d, retrying in %.0fs %s"
                % (type(exc).__name__, failures, attempts, wait, error_detail(exc)),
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


def collect(repo: str, sha: str, token: str, cache: dict | None = None, lazy: bool = False,
            event: str = "") -> tuple[list[dict], list[dict]]:
    """Return (other_runs, other_jobs) excluding this workflow; the newest
    run of each workflow for the gate's own event (see latest_runs).

    One sha collects runs from several events: a push to release, a merge
    group entry, the pull request into main. Each event is its own wave
    with its own job selection (pytest_windows is skipped on a merge group
    into release and runs on the pull request into main). The gate for an
    event reads only that event's runs; with event empty it reads all.

    lazy skips the jobs of a run that has not finished: the gate waits for
    the run anyway, so they cannot change its answer, and each one costs a
    request. cache keeps the jobs of finished runs so they are fetched once."""
    runs = []
    for run in latest_runs(list_runs(repo, sha, token)):
        name = run.get("name") or ""
        if name == SELF_WORKFLOW:
            continue
        if event and (run.get("event") or "") != event:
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


def make_collector(lazy: bool = True, event: str = ""):
    """A collect that polls with one request while runs are in flight and
    fetches the jobs of each finished run once. lazy=False also reads the
    jobs of runs in flight (the one-pass gate needs them)."""
    cache: dict = {}

    def collector(repo: str, sha: str, token: str):
        return collect(repo, sha, token, cache=cache, lazy=lazy, event=event)

    return collector


def job_finished(job: dict) -> bool:
    """True when the job has a terminal conclusion or is completed.

    The jobs API can keep status=in_progress for a few seconds after
    GitHub has already recorded the conclusion and unblocked needs.
    """
    conclusion = (job.get("conclusion") or "").lower()
    if conclusion in OK or conclusion in BAD:
        return True
    return (job.get("status") or "").lower() == "completed"


def lagging_unfinished(reasons: list[str]) -> bool:
    """True when the only pending work looks like a just-finished job.

    The last signal starts once its needs (including that job) are
    green. If it then exits without publishing, no later signal will
    complete the required check.
    """
    if any(r.startswith("missing workflow ") for r in reasons):
        return False
    lag = [
        r for r in reasons
        if r.startswith("job ") and r.split("=", 1)[-1] == "in_progress"
    ]
    rest = [r for r in reasons if r not in lag and not r.startswith("run ")]
    if rest:
        return False
    return 1 <= len(lag) <= 3


def pending(event: str, runs: list[dict], jobs: list[dict], into_main: bool = False) -> list[str]:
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
        if (job.get("name") or "") in NO_WAIT_JOBS:
            continue
        if job_finished(job):
            continue
        status = (job.get("status") or "").lower() or "in_progress"
        reasons.append(f"job {job.get('name')}={status}")
    if into_main:
        have_jobs = {(job.get("name") or "") for job in jobs}
        for name in MAIN_EXPECTED_JOBS:
            if name not in have_jobs:
                reasons.append(f"missing job {name}")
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
    into_main: bool | None = None,
) -> int:
    if into_main is None:
        into_main = targets_main()
    if collector is None:
        collector = make_collector(event=event)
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
                if rate_limited(exc):
                    print("ci_gate failed: %s. %s" % (rate_limit_message(exc), error_detail(exc)))
                else:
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
        reasons = pending(event, runs, jobs, into_main=into_main)
        if not reasons:
            ok, bad, results = evaluate(jobs, event, into_main=into_main)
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


def _post(url: str, token: str, body: dict) -> dict | list:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "accept": "application/vnd.github+json",
            "Content-Type": "application/json",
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


def publish_check_run(repo: str, sha: str, token: str, status: str, conclusion: str = "", summary: str = "") -> None:
    """Create the required check named ci_gate for this sha (release ruleset)."""
    payload = {
        "name": SELF_WORKFLOW,
        "head_sha": sha,
        "status": status,
        "output": {"title": SELF_WORKFLOW, "summary": summary or conclusion or status},
    }
    if status == "completed":
        payload["conclusion"] = conclusion or "failure"
    _post(f"https://api.github.com/repos/{repo}/check-runs", token, payload)


def finished_runs(runs: list[dict], jobs: list[dict]) -> list[dict]:
    """Runs whose own jobs are all done, with the run marked completed.

    The signal job runs inside the workflow it reports on, so that run
    stays in_progress until the signal job ends. Read it by its other
    jobs instead; an advisory job still running keeps the run open."""
    out = []
    for run in runs:
        mine = [j for j in jobs if (j.get("workflow") or "") == (run.get("name") or "")
                and (j.get("name") or "") not in NO_WAIT_JOBS]
        if (run.get("status") or "").lower() != "completed" and mine and all(
            job_finished(j) for j in mine
        ):
            run = dict(run, status="completed")
        out.append(run)
    return out


def evaluate_once(
    repo: str,
    sha: str,
    token: str,
    event: str,
    collector=None,
    publisher=None,
    sleep=time.sleep,
    now=time.time,
    rand=random.random,
    into_main: bool | None = None,
) -> int:
    """One pass over the jobs on this sha.

    Does not sleep while other workflows are still running. If the only
    pending work is a small number of jobs that still look in_progress,
    retries a few times: the last signal can start after needs are
    green while the jobs API still lists a just-finished job as running.
    now and rand are accepted so callers can pass the same hooks as
    wait_and_evaluate; this path does not use them.
    """
    del now, rand
    if into_main is None:
        into_main = targets_main()
    if collector is None:
        collector = make_collector(lazy=False, event=event)

    def publish(status: str, conclusion: str = "", summary: str = "") -> None:
        if publisher is not None:
            publisher(status, conclusion, summary)

    def one_pass():
        runs, jobs = collector(repo, sha, token)
        reasons = pending(event, finished_runs(runs, jobs), jobs, into_main=into_main)
        ok, bad, results = evaluate(
            jobs, event, into_main=into_main,
            settled=not [r for r in reasons if not r.startswith("missing job ")],
        )
        return ok, bad, results, reasons

    try:
        ok, bad, results, reasons = one_pass()
        tries = 0
        while ok and lagging_unfinished(reasons) and tries < SETTLE_TRIES:
            sleep(SETTLE_SLEEP_S)
            tries += 1
            ok, bad, results, reasons = one_pass()
    except Exception as exc:  # noqa: BLE001 - rate limits and API errors go red
        if rate_limited(exc):
            msg = "ci_gate failed: %s. %s" % (rate_limit_message(exc), error_detail(exc))
        else:
            msg = "ci_gate failed: GitHub API error: %s: %s %s" % (
                type(exc).__name__, exc, error_detail(exc),
            )
        print(msg)
        publish("completed", "failure", msg)
        return 1
    if not ok:
        msg = "ci_gate failed: " + ", ".join(bad)
        print("ci_gate jobs:", json.dumps(results, sort_keys=True))
        print(msg)
        publish("completed", "failure", msg)
        return 1
    if reasons:
        # Publish nothing: a check left in_progress by an early signal job
        # would never close. The last workflow to finish publishes.
        print("waiting: " + "; ".join(reasons), flush=True)
        return 0
    print("ci_gate jobs:", json.dumps(results, sort_keys=True))
    print("ci_gate ok")
    publish("completed", "success", "ci_gate ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="decide in one pass; do not wait")
    ap.add_argument("--publish-check", action="store_true", help="post the required ci_gate check run")
    ap.add_argument("--wait", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--sha", default=os.environ.get("HEAD_SHA") or os.environ.get("GITHUB_SHA", ""))
    ap.add_argument("--event", default=os.environ.get("EVENT_NAME", "pull_request"))
    ap.add_argument("--token", default=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", ""))
    args = ap.parse_args(argv)
    if args.wait or not args.once:
        ap.error("pass --once (the gate must not hold a runner while waiting)")
    if not (args.repo and args.sha and args.token):
        print("ci_gate failed: repo, sha, and token are required", file=sys.stderr)
        return 2
    publisher = None
    if args.publish_check:
        def publisher(status: str, conclusion: str = "", summary: str = "") -> None:
            publish_check_run(args.repo, args.sha, args.token, status, conclusion, summary)
    return evaluate_once(args.repo, args.sha, args.token, args.event, publisher=publisher)


if __name__ == "__main__":
    sys.exit(main())
