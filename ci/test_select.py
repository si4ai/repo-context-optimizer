"""Select CI jobs for the paths changed between two commits.

Reads ci/test-select.toml. Each [[rule]] has paths (globs) and jobs.
A changed file runs the union of jobs from every rule it matches.
A file that matches nothing runs nothing. "**" is zero or more
directories. Job names other than those in KNOWN_JOBS are an error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - py3.11+ is required
    tomllib = None  # type: ignore

# Path-selected PR jobs. spin and readme_ledger are not here: they
# run only during Validator's Pass, via workflow_dispatch.
KNOWN_JOBS = (
    "pytest",
    "pytest_windows",
    "package",
    "config_tamper",
    "hidden_code_report",
)

ZERO_SHA = "0" * 40


def ref_name(ref: str) -> str:
    """Branch name from a ref (refs/heads/main or main)."""
    ref = (ref or "").strip()
    prefix = "refs/heads/"
    if ref.startswith(prefix):
        return ref[len(prefix):]
    return ref


def targets_main(env: dict[str, str] | None = None) -> bool:
    """True when the pull request or merge group targets main.

    This sets the pytest_windows select flag for a pull request or
    merge-queue entry whose base is main. The gate plan (ci/gate.toml)
    runs pytest_windows only on a release fold into main (a pull
    request from release/* whose base is main) and on a v* tag, not on
    every merge into main. pytest_macos is dropped from the plan until
    it can run reliably on hosted macOS runners. The head branch is not
    checked here.
    """
    env = os.environ if env is None else env
    event = env.get("EVENT_NAME", "")
    if event == "pull_request":
        base = ref_name(env.get("PR_BASE_REF") or env.get("GITHUB_BASE_REF") or "")
        return base == "main"
    if event == "merge_group":
        base = ref_name(env.get("MQ_BASE_REF") or env.get("GITHUB_BASE_REF") or "")
        return base == "main"
    return False


def apply_event_jobs(chosen: set[str], env: dict[str, str] | None = None) -> set[str]:
    """Set the pytest_windows select flag only when the event targets main."""
    chosen = set(chosen)
    if targets_main(env):
        chosen.add("pytest_windows")
    else:
        chosen.discard("pytest_windows")
    return chosen



class MapError(Exception):
    """The map file is missing a field or names an unknown job."""


def match_glob(path: str, pattern: str) -> bool:
    """Match a repo-relative path. ** is zero or more directories."""
    return _match(path.split("/"), pattern.split("/"))


def _match(path: list[str], pattern: list[str]) -> bool:
    if not pattern:
        return not path
    if pattern[0] == "**":
        if _match(path, pattern[1:]):
            return True
        return bool(path) and _match(path[1:], pattern)
    if not path or not _segment(path[0], pattern[0]):
        return False
    return _match(path[1:], pattern[1:])


def _segment(text: str, pattern: str) -> bool:
    i = 0
    j = 0
    star = -1
    mark = -1
    while i < len(text):
        if j < len(pattern) and (pattern[j] == "?" or pattern[j] == text[i]):
            i += 1
            j += 1
        elif j < len(pattern) and pattern[j] == "*":
            star = j
            mark = i
            j += 1
        elif star >= 0:
            mark += 1
            i = mark
            j = star + 1
        else:
            return False
    while j < len(pattern) and pattern[j] == "*":
        j += 1
    return j == len(pattern)


def load_map(path: Path) -> tuple[list[tuple[list[str], list[str]]], list[str]]:
    """Return rules and the sorted job names the map mentions."""
    if tomllib is None:
        raise MapError("python 3.11 or newer is required")
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MapError("cannot read map: %s" % exc) from exc
    try:
        data = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as exc:
        raise MapError("map is not valid toml: %s" % exc) from exc
    rules_raw = data.get("rule", [])
    if not isinstance(rules_raw, list):
        raise MapError("rule must be a list of tables")
    rules: list[tuple[list[str], list[str]]] = []
    seen: set[str] = set()
    for rule in rules_raw:
        if not isinstance(rule, dict):
            raise MapError("rule must be a table")
        paths = rule.get("paths")
        jobs = rule.get("jobs")
        if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
            raise MapError("rule paths must be a list of strings")
        if not isinstance(jobs, list) or not all(isinstance(item, str) for item in jobs):
            raise MapError("rule jobs must be a list of strings")
        for job in jobs:
            if job not in KNOWN_JOBS:
                raise MapError("unknown job name: %s" % job)
            seen.add(job)
        rules.append((paths, jobs))
    return rules, sorted(seen)


def changed_paths(base: str, head: str) -> list[str]:
    """Repo-relative paths from git diff --name-only --no-renames -z BASE...HEAD."""
    proc = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", "%s...%s" % (base, head)],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise MapError(err or "git diff failed")
    names = proc.stdout.decode("utf-8", "replace").split("\0")
    return [name for name in names if name]


def select_jobs(paths: list[str], rules: list[tuple[list[str], list[str]]]) -> set[str]:
    """Union of jobs from every rule a changed path matches."""
    chosen: set[str] = set()
    for path in paths:
        for globs, jobs in rules:
            if any(match_glob(path, glob) for glob in globs):
                chosen.update(jobs)
    return chosen


def write_output(chosen: set[str], dest: str) -> None:
    """Append job=true|false lines. One line per known job."""
    with open(dest, "a", encoding="utf-8", newline="\n") as handle:
        for job in KNOWN_JOBS:
            handle.write("%s=%s\n" % (job, "true" if job in chosen else "false"))


def range_from_env(env: dict[str, str] | None = None) -> tuple[str, str] | None:
    """Return (base, head) from GitHub event env, or None when there is no range.

    workflow_dispatch has no commit range. A zero base (first push of a
    branch) is returned as-is so the caller can select every known job.
    """
    env = os.environ if env is None else env
    event = env.get("EVENT_NAME", "")
    if event == "pull_request":
        return env.get("PR_BASE", ""), env.get("PR_HEAD", "")
    if event == "merge_group":
        return env.get("MQ_BASE", ""), env.get("MQ_HEAD", "")
    if event == "push":
        return env.get("PUSH_BEFORE", ""), env.get("PUSH_AFTER", "")
    return None


def run(base: str, head: str, map_path: Path) -> int:
    rules, _jobs = load_map(map_path)
    if base == ZERO_SHA:
        chosen = set(KNOWN_JOBS)
    else:
        chosen = select_jobs(changed_paths(base, head), rules)
    for job in sorted(chosen):
        print(job)
    output = os.environ.get("GITHUB_OUTPUT", "")
    if output:
        write_output(chosen, output)
    return 0


def choose_jobs(base: str, head: str, map_path: Path, env: dict[str, str] | None = None) -> set[str]:
    """Path-selected jobs, then the pytest_windows select flag when the event targets main."""
    rules, _jobs = load_map(map_path)
    if base == ZERO_SHA:
        chosen = set(KNOWN_JOBS)
    else:
        chosen = select_jobs(changed_paths(base, head), rules)
    return apply_event_jobs(chosen, env)


def run_from_env(map_path: Path, env: dict[str, str] | None = None) -> int:
    """Select from EVENT_NAME and the matching sha env vars."""
    env = os.environ if env is None else env
    pair = range_from_env(env)
    if pair is None:
        output = env.get("GITHUB_OUTPUT") or os.environ.get("GITHUB_OUTPUT", "")
        if output:
            write_output(apply_event_jobs(set(), env), output)
        return 0
    base, head = pair
    if not base or not head:
        raise MapError("base and head sha are required for this event")
    chosen = choose_jobs(base, head, map_path, env)
    for job in sorted(chosen):
        print(job)
    output = env.get("GITHUB_OUTPUT") or os.environ.get("GITHUB_OUTPUT", "")
    if output:
        write_output(chosen, output)
    return 0



# ------------------------------------------------- map checks on a change
#
# Two checks of the old hidden-code report that rco suspects does not
# make, moved here (it reads this map): a changed file that can run code
# and that no rule of the map matches, and a path pattern removed from
# the map. Report only: exit 0 even with findings; a git failure exits 2.

DEFAULT_MAP = "ci/test-select.toml"

_EXEC_SUFFIXES = {".py", ".pth", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ps1", ".pyw"}
_EXEC_NAMES = {
    "conftest.py", "sitecustomize.py", "usercustomize.py", "setup.py", "setup.cfg",
    "makefile", "gnumakefile", "dockerfile",
}


class _Change:
    def __init__(self, path: str) -> None:
        self.path = path
        self.status = "M"
        self.new_mode = ""


def _git_text(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False, timeout=120)
    if proc.returncode != 0:
        raise OSError(proc.stderr.decode("utf-8", "replace").strip() or "git %s failed" % args[0])
    return proc.stdout.decode("utf-8", "surrogateescape")


def _git_bytes(root: Path, *args: str) -> bytes | None:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False, timeout=120)
    return proc.stdout if proc.returncode == 0 else None


def read_changes(root: Path, base: str, head: str) -> list[_Change]:
    """Path, status and new mode of each file in git diff base..head."""
    import re

    raw = _git_text(root, "diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0",
                    "%s..%s" % (base, head), "--")
    changes: list[_Change] = []
    cur: _Change | None = None
    for line in raw.split("\n"):
        if line.startswith("diff --git "):
            m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*)"?$', line)
            path = m.group(2) if m else line.split(" b/", 1)[-1]
            cur = _Change(path)
            changes.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith("new file mode "):
            cur.status, cur.new_mode = "A", line.split()[-1]
        elif line.startswith("deleted file mode "):
            cur.status = "D"
        elif line.startswith("new mode "):
            cur.new_mode = line.split()[-1]
        elif line.startswith("index ") and len(line.split()) == 3:
            cur.new_mode = cur.new_mode or line.split()[-1]
    return changes


def _globs_from_toml(text: str) -> list[str]:
    if tomllib is None:
        raise MapError("python 3.11 or newer is required")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return []
    out: list[str] = []
    for rule in data.get("rule", []) or []:
        if isinstance(rule, dict):
            out.extend(p for p in rule.get("paths", []) or [] if isinstance(p, str))
    return out


def _exec_reason(root: Path, head: str, ch: _Change) -> str | None:
    name = ch.path.rsplit("/", 1)[-1]
    low = name.casefold()
    if low in _EXEC_NAMES or low.startswith("dockerfile"):
        return "runs code (%s)" % name
    suffix = os.path.splitext(low)[1]
    if suffix in _EXEC_SUFFIXES:
        return "runs code (%s)" % suffix
    if ch.new_mode == "100755":
        return "exec bit set"
    blob = _git_bytes(root, "show", "%s:%s" % (head, ch.path))
    if blob and blob.startswith(b"#!"):
        return "shebang"
    return None


def map_findings(root: Path, base: str, head: str, map_rel: str = DEFAULT_MAP) -> list[tuple[str, str, str]]:
    """(check, where, reason) for unmapped files that run code and for map pattern removals."""
    changes = read_changes(root, base, head)
    text = _git_bytes(root, "show", "%s:%s" % (head, map_rel))
    globs = _globs_from_toml(text.decode("utf-8", "replace")) if text else []
    out: list[tuple[str, str, str]] = []
    for ch in changes:
        if ch.status == "D":
            continue
        if any(match_glob(ch.path, g) for g in globs):
            continue
        reason = _exec_reason(root, head, ch)
        if reason:
            out.append(("unmapped-exec", ch.path, "no test-select rule; %s" % reason))
    if any(ch.path == map_rel for ch in changes):
        old = _git_bytes(root, "show", "%s:%s" % (base, map_rel))
        new = _git_bytes(root, "show", "%s:%s" % (head, map_rel))
        og = _globs_from_toml(old.decode("utf-8", "replace")) if old else []
        ng = _globs_from_toml(new.decode("utf-8", "replace")) if new else []
        gone = [g for g in og if g not in ng]
        if gone:
            for g in gone:
                out.append(("test-select-map", map_rel, "test-select path pattern removed or narrowed: %s" % g))
        else:
            out.append(("test-select-map", map_rel, "test-select map changed (no pattern removed)"))
    return sorted(set(out), key=lambda f: (f[0] != "unmapped-exec", f[1], f[2]))


def map_report_markdown(found: list[tuple[str, str, str]], base: str, head: str) -> str:
    lines = ["test-select map report for %s..%s" % (base[:12], head[:12]), ""]
    lines += ["| check | findings |", "|---|---|"]
    for name in ("unmapped-exec", "test-select-map"):
        lines.append("| %s | %d |" % (name, sum(1 for f in found if f[0] == name)))
    lines.append("")
    if not found:
        lines.append("No findings.")
        return "\n".join(lines) + "\n"
    lines += ["| check | where | reason |", "|---|---|---|"]
    for name, where, reason in found:
        lines.append("| %s | %s | %s |" % (name, chr(96) + where + chr(96), reason.replace("|", "\\|")))
    return "\n".join(lines) + "\n"


def run_map_report(root: Path, base: str, head: str, map_rel: str) -> int:
    try:
        base = _git_text(root, "rev-parse", "--verify", "%s^{commit}" % base).strip()
        head = _git_text(root, "rev-parse", "--verify", "%s^{commit}" % head).strip()
        found = map_findings(root, base, head, map_rel)
    except (OSError, subprocess.SubprocessError) as exc:
        print("test_select: %s" % exc, file=sys.stderr)
        return 2
    sys.stdout.write(map_report_markdown(found, base, head))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="select CI jobs from changed paths")
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--from-env", action="store_true")
    parser.add_argument("--map", default="ci/test-select.toml")
    parser.add_argument("--map-report", action="store_true",
                        help="report changed files that run code and match no rule, and map patterns removed")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="git work tree for --map-report")
    args = parser.parse_args(argv)
    if args.map_report:
        if not args.base:
            parser.error("--map-report needs --base")
        return run_map_report(args.root, args.base, args.head or "HEAD", args.map)
    try:
        if args.from_env:
            return run_from_env(Path(args.map))
        if not args.base or not args.head:
            parser.error("pass --base and --head, or --from-env")
        return run(args.base, args.head, Path(args.map))
    except MapError as exc:
        print("test_select: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())


