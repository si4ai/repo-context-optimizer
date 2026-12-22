"""Run pytest for the tests `rco tests` selects between two commits.

Fall back to the full suite when rco errors, returns an unknown select
value, or returns an empty test list for a source change. A docs-only
change (select "none") runs no tests. Writes the decision and the selected
list to the job summary when GITHUB_STEP_SUMMARY is set.

RCO_PASSED holds records of trees already tested green (space
separated, from earlier green runs; see the pytest job in ci.yml). They
go to `rco tests --passed`, so a tree that already passed runs no tests
and a changed one runs only the tests for the diff from the nearest
green tree. An unusable record changes nothing.

The fold into main runs the full suite in a separate job; this runner
is for card pull requests.

--os windows|macos|linux runs only the tests `rco tests --os OS` keeps
for that OS, at HEAD (card 1618). There an empty list runs no tests,
never the whole suite; only an rco error falls back to every test.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

# Reuse the event-to-range helper already used by the path-select job.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci.test_select import ZERO_SHA, range_from_env  # noqa: E402


def is_source_path(path: str) -> bool:
    """A code or test path, not documentation."""
    lower = path.replace("\\", "/").casefold()
    if lower.startswith("docs/") or lower.startswith("doc/"):
        return False
    if lower.endswith((".md", ".rst", ".adoc", ".txt")) and "/tests/" not in f"/{lower}":
        return False
    if lower in {"readme.md", "changelog.md", "license", "license.md"}:
        return False
    return True


def decide(report: dict) -> tuple[str, list[str], str]:
    """Return (mode, tests, reason). mode is none, tests, or all."""
    select = report.get("select")
    tests = [str(t) for t in (report.get("tests") or []) if t]
    changed = [str(p) for p in (report.get("changed") or [])]
    docs = set(str(p) for p in (report.get("docs") or []))
    if select not in {"all", "tests", "none"}:
        return "all", [], "rco tests returned an unknown select value %r; running every test" % (select,)
    if select == "all":
        reasons = report.get("reasons") or []
        extra = ("; " + "; ".join(str(r) for r in reasons)) if reasons else ""
        return "all", [], "rco tests selected every test" + extra
    if select == "none" or not tests:
        source = [p for p in changed if p not in docs and is_source_path(p)]
        if source:
            return (
                "all",
                [],
                "rco tests returned no tests for a source change (%s); running every test"
                % ", ".join(source),
            )
        return "none", [], "rco tests selected no tests (docs or ignored changes)"
    runnable = [t for t in tests if t.endswith(".py")]  # pytest cannot take a .java or .kt test file
    if len(runnable) < len(tests):
        if not runnable:
            return "all", [], "rco tests selected only files pytest cannot run (%s); running every test" % ", ".join(tests)
        return "tests", runnable, "rco tests selected %d test file(s); %d more are not pytest files" % (
            len(runnable), len(tests) - len(runnable))
    return "tests", tests, "rco tests selected %d test file(s)" % len(tests)


def passed_args(records: str) -> list[str]:
    """`--passed R` for each record in RCO_PASSED."""
    out: list[str] = []
    for rec in records.split():
        out += ["--passed", rec]
    return out


def rco_env(repo: Path) -> dict[str, str]:
    """The environment every `rco tests` call here runs in: rco from the tree
    under test (its src first on PYTHONPATH). PYTHONPATH is part of the
    environment digest, so the selection (--passed) and the record (--record)
    must see the same value, or a record never matches its own job."""
    env = os.environ.copy()
    src = str(repo / "src")
    prev = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p and p != src]
    env["PYTHONPATH"] = os.pathsep.join([src, *prev])
    return env


_ENV_LINES = (
    "import sys\n"
    "from pathlib import Path\n"
    "from rco.ci import env\n"
    "e = env.detect(Path(sys.argv[1]))\n"
    "print('env digest', e.digest)\n"
    "for c in e.components:\n"
    "    print('  ', c.name, c.sha)\n"
)


def describe_env(repo: Path, label: str) -> str:
    """The environment digest and each component's hash, in rco_env, for the job log.

    A pass record only counts when its digest equals this run's, so when a
    record is read and still skips nothing, comparing this block before the
    tests with the one after them names the component that differs."""
    proc = subprocess.run([sys.executable, "-c", _ENV_LINES, str(repo)], cwd=repo, env=rco_env(repo),
                          check=False, capture_output=True, text=True)
    body = proc.stdout.strip() or "(not detected: %s)" % (proc.stderr.strip().splitlines() or ["?"])[-1]
    return "%s\n%s" % (label, body)


def kind_file(repo: Path) -> Path:
    """Where run() leaves what ran, for record(): inside .git, so no checkout sees it."""
    return repo / ".git" / "rco-run-kind"


def record(repo: Path) -> int:
    """Print HEAD's pass record (`rco tests --record`), in rco_env. Only a run of
    every test is a full pass: after anything else (the direct set, no tests, no
    note of the run) the record is narrowed, which skips the same tree and is never
    the base of a later selection."""
    print(describe_env(repo, "environment after the tests"), file=sys.stderr)
    try:
        full = kind_file(repo).read_text(encoding="utf-8").strip() == "all"
    except OSError:
        full = False
    proc = subprocess.run([sys.executable, "-m", "rco", "tests", "--record", *(["--full"] if full else []),
                           "--format", "markdown", "--repo", str(repo)],
                          cwd=repo, env=rco_env(repo), check=False)
    return proc.returncode


def load_os_report(os_name: str, repo: Path) -> tuple[dict | None, str]:
    """Run `rco tests --os OS` at HEAD in the tree under test. On error return (None, reason)."""
    proc = subprocess.run(
        [sys.executable, "-m", "rco", "tests", "--os", os_name, "--format", "json", "--repo", str(repo)],
        cwd=repo,
        env=rco_env(repo),
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or "exit %d" % proc.returncode
        return None, "rco tests --os %s failed (%s); running every test" % (os_name, err.splitlines()[-1])
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return None, "rco tests --os %s wrote invalid json (%s); running every test" % (os_name, exc)
    if not isinstance(data, dict):
        return None, "rco tests --os %s returned a non-object; running every test" % os_name
    return data, ""


def decide_os(report: dict, os_name: str) -> tuple[str, list[str], str]:
    """Return (mode, tests, reason) for an OS selection. An empty list is none, not all."""
    select = report.get("select")
    tests = [str(t) for t in (report.get("tests") or []) if t]
    if select not in {"tests", "none"}:
        return "all", [], "rco tests --os %s returned an unknown select value %r; running every test" % (os_name, select)
    runnable = [t for t in tests if t.endswith(".py")]  # pytest cannot take a .java or .kt test file
    if not runnable:
        return "none", [], "rco tests --os %s selected no tests; running no tests" % os_name
    return "tests", runnable, "rco tests --os %s selected %d test file(s)" % (os_name, len(runnable))


def run_os(
    os_name: str,
    repo: Path,
    pytest_args: list[str],
    *,
    loader: Callable[[str, Path], tuple[dict | None, str]] = load_os_report,
) -> int:
    report, error = loader(os_name, repo)
    if report is None:
        mode, tests, reason = "all", [], error
    else:
        mode, tests, reason = decide_os(report, os_name)
    write_summary(mode, tests, reason, os.environ.get("GITHUB_STEP_SUMMARY", ""))
    return run_pytest(mode, tests, pytest_args, repo)


def load_report(base: str, head: str, repo: Path) -> tuple[dict | None, str]:
    """Run `rco tests` in the tree under test. On error return (None, reason)."""
    env = rco_env(repo)
    proc = subprocess.run(
        [sys.executable, "-m", "rco", "tests", base, head, "--format", "json", "--repo", str(repo),
         *passed_args(os.environ.get("RCO_PASSED", ""))],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or "exit %d" % proc.returncode
        return None, "rco tests failed (%s); running every test" % err.splitlines()[-1]
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return None, "rco tests wrote invalid json (%s); running every test" % exc
    if not isinstance(data, dict):
        return None, "rco tests returned a non-object; running every test"
    return data, ""


def write_summary(mode: str, tests: list[str], reason: str, dest: str) -> None:
    lines = ["# pytest selection", "", reason, "", "mode: `%s`" % mode, ""]
    if mode == "tests":
        lines += ["## Selected tests", ""]
        lines += ["- `%s`" % t for t in tests] or ["- none"]
    elif mode == "all":
        lines += ["Running the full suite.", ""]
    else:
        lines += ["Running no tests.", ""]
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if dest:
        with open(dest, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


def run_pytest(mode: str, tests: list[str], pytest_args: list[str], cwd: Path) -> int:
    if mode == "none":
        return 0
    cmd = [sys.executable, "-m", "pytest"]
    if mode == "tests":
        cmd.extend(tests)
    cmd.extend(pytest_args)
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=cwd, check=False)
    return proc.returncode


def run(
    base: str,
    head: str,
    repo: Path,
    pytest_args: list[str],
    *,
    loader: Callable[[str, str, Path], tuple[dict | None, str]] = load_report,
) -> int:
    if base == ZERO_SHA:
        mode, tests, reason = "all", [], "first push of a branch; running every test"
    else:
        if os.environ.get("GITHUB_ACTIONS"):
            print(describe_env(repo, "environment before the tests"), flush=True)
        report, error = loader(base, head, repo)
        if report is None:
            mode, tests, reason = "all", [], error
        else:
            mode, tests, reason = decide(report)
            passed = report.get("passed")
            if isinstance(passed, dict) and passed.get("records"):
                reason += "; pass record: %s (%s)" % (passed.get("mode"), passed.get("reason"))
    write_summary(mode, tests, reason, os.environ.get("GITHUB_STEP_SUMMARY", ""))
    try:
        kind_file(repo).write_text(mode + "\n", encoding="utf-8")
    except OSError:
        pass  # no .git here: record() then says narrowed
    return run_pytest(mode, tests, pytest_args, repo)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="run pytest for the tests rco tests selects")
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--from-env", action="store_true")
    parser.add_argument("--record", action="store_true",
                        help="print HEAD's pass record, with the PYTHONPATH the selection used")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--os", dest="os_name", choices=("linux", "windows", "macos"),
                        help="run only the tests rco tests --os OS keeps at HEAD")
    parser.add_argument("pytest_args", nargs="*", help="extra args passed to pytest")
    args = parser.parse_args(argv)
    if args.record:
        return record(Path(args.repo))
    if args.os_name:
        if args.base or args.head or args.from_env:
            parser.error("--os runs at HEAD; do not combine it with --base, --head or --from-env")
        return run_os(args.os_name, Path(args.repo), args.pytest_args)
    if args.from_env:
        pair = range_from_env()
        if pair is None:
            print("run_selected_tests: no commit range for this event; running every test")
            write_summary(
                "all",
                [],
                "no commit range for this event; running every test",
                os.environ.get("GITHUB_STEP_SUMMARY", ""),
            )
            return run_pytest("all", [], args.pytest_args, Path(args.repo))
        base, head = pair
    else:
        if not args.base or not args.head:
            parser.error("pass --base and --head, or --from-env")
        base, head = args.base, args.head
    if not base or not head:
        print("run_selected_tests: base and head sha are required", file=sys.stderr)
        return 2
    return run(base, head, Path(args.repo), args.pytest_args)


if __name__ == "__main__":
    sys.exit(main())
