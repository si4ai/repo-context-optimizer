"""rco conform check-ci: graph-derived CI trigger coverage.

The watched files of a protocol are the files conformance.toml declares for it
(model and its includes, code, tests, concurrency and fault tests, anchors) plus
direct dependencies from rco's import graph (and direct callers when
[ci] include_callers = true). SQL state stores count too: a non-doc SQL file
that names a declared state store, and a SQL file named by a declared code file.

The CI trigger is read from the workflow files: the on.<event>.paths and
paths-ignore filters, an in-workflow selector job (a job that writes
run=true/false or selected=true/false to GITHUB_OUTPUT), or ci/test-select.toml
rules referenced by the workflow. A watched file that no pattern selects is a
miss: a change to it would skip the protocol checks. Anything the analysis
cannot read (a missing declared file, an unparsable workflow, a missing or
unreadable named job, a workflow with no readable path filter or selector, or a
dynamic pattern) fails closed.
"""
from __future__ import annotations

import fnmatch
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from rco.conform import bypass, manifest as mf
from rco.conform.results import Finding, RunSummary, Status
from rco.conform.spin import model_files
from rco.core import reader, textio
from rco.core.output import Exit

EVENTS = ("pull_request", "pull_request_target", "push", "merge_group")
GLOB_CHARS = set("*?[")
PATHLIKE = re.compile(r"^[A-Za-z0-9_.\-/*?\[\]]+$")
STRING = re.compile(r'\"([^\"\n]+)\"|\'([^\'\n]+)\'')
SQL_NAME = re.compile(r"[A-Za-z0-9_./-]+\.sql\b")
OUTPUT_WRITE = re.compile(r"GITHUB_OUTPUT")
RUN_FLAG = re.compile(r"\b(?:run|selected)=")
PLAN_JOB = re.compile(r"outputs\.plan[^\n]*?['\"]([A-Za-z0-9_.-]+)['\"]")
TEST_SELECT_REF = re.compile(r"[A-Za-z0-9_./-]*test-select\.toml")


@dataclass
class Derived:
    """watched files per protocol, and the reasons the analysis is uncertain."""

    watched: dict[str, set[str]] = field(default_factory=dict)
    reasons: dict[str, set[str]] = field(default_factory=dict)
    uncertain: list[Finding] = field(default_factory=list)

    def all_files(self) -> set[str]:
        out: set[str] = set()
        for files in self.watched.values():
            out |= files
        return out


@dataclass
class PathFilter:
    """one path filter that decides whether protocol checks run."""

    workflow: str
    where: str
    patterns: tuple[str, ...] | None  # None: no filter or uncertain
    ignore: tuple[str, ...] = ()
    uncertain: str = ""


def _is_sql(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() == ".sql"


def repo_files(repo: Path) -> list[str]:
    done = textio.run_outside(["git", "-C", str(repo), "ls-files", "-z", "--cached", "--others",
                               "--exclude-standard"])
    if done.returncode != 0:
        return sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*") if p.is_file())
    return sorted({p for p in textio.decode_outside(done.stdout).split("\0") if p})


def expand(pattern: str, files: list[str]) -> list[str]:
    if not (set(pattern) & GLOB_CHARS):
        return [pattern] if pattern in files or (pattern.endswith("/") and any(f.startswith(pattern) for f in files)) else []
    if pattern.endswith("/"):
        pattern += "**"
    return [f for f in files if fnmatch.fnmatchcase(f, pattern)
            or ("**/" in pattern and fnmatch.fnmatchcase(f, pattern.replace("**/", "", 1)))]


def _import_graph(repo: Path, files: list[str]) -> dict[str, tuple[str, ...]] | None:
    try:
        from rco.core.imports import file_graph
        sources = {}
        for f in files:
            p = repo / f
            if p.is_file() and p.stat().st_size <= 2_000_000:
                sources[f] = reader.read_file(p)
        return file_graph(files, sources)
    except Exception:  # noqa: BLE001 - an unreadable graph is uncertain, and uncertain fails closed
        return None


def derive(repo: Path, manifest: mf.Manifest, manifest_path: str) -> Derived:
    files = repo_files(repo)
    known = set(files)
    out = Derived()
    graph = _import_graph(repo, files)
    reverse: dict[str, set[str]] = {}
    if graph is not None and manifest.ci.include_callers:
        for src, deps in graph.items():
            for dep in deps:
                reverse.setdefault(dep, set()).add(src)
    sql_files = [f for f in files if _is_sql(f) and not bypass.is_skipped(f)]
    for decl in manifest.protocols:
        if decl.mode == "legacy":
            continue
        watched: set[str] = {manifest_path}
        reasons: dict[str, set[str]] = {manifest_path: {"manifest"}}
        declared: list[tuple[str, str]] = []
        if decl.model:
            declared.append((decl.model, "model"))
            for inc in model_files(repo / decl.model)[1:]:
                try:
                    declared.append((inc.relative_to(repo.resolve()).as_posix(), "model include"))
                except ValueError:
                    out.uncertain.append(Finding(decl.name, "ci", decl.model,
                                                 "model includes inside the repo", str(inc), Status.TOOL_ERROR))
        for group, label in ((decl.code, "code"), (decl.tests, "tests"),
                             (decl.concurrency_tests, "concurrency test"), (decl.fault_tests, "fault test"),
                             (decl.traces, "trace")):
            declared += [(p, label) for p in group]
        for cdecl in manifest.contracts:
            if cdecl.protocol == decl.name:
                declared.append((cdecl.spec, "contract"))
        for t in decl.spec.transitions:
            for a in t.anchors:
                declared.append((a.partition(":")[0], "anchor"))
        code_files: set[str] = set()
        for pattern, label in declared:
            hits = expand(pattern, files)
            if pattern in known:
                hits = [pattern]
            if not hits and (repo / pattern).is_dir():
                hits = [f for f in files if f.startswith(pattern.rstrip("/") + "/")]
            if not hits:
                out.uncertain.append(Finding(decl.name, pattern, label, "a file in the repo",
                                             "missing (analysis uncertain)", Status.TOOL_ERROR))
                continue
            for h in hits:
                watched.add(h)
                reasons.setdefault(h, set()).add(label)
                if label in ("code", "anchor"):
                    code_files.add(h)
        if graph is None:
            out.uncertain.append(Finding(decl.name, "ci", "import graph", "readable import graph",
                                         "graph analysis failed", Status.TOOL_ERROR))
        else:
            for c in sorted(code_files):
                if manifest.ci.include_callers:
                    for caller in sorted(reverse.get(c, ())):
                        if bypass.is_skipped(caller):
                            continue
                        watched.add(caller)
                        reasons.setdefault(caller, set()).add(f"caller of {c}")
                for dep in graph.get(c, ()):
                    if bypass.is_skipped(dep):
                        continue
                    watched.add(dep)
                    reasons.setdefault(dep, set()).add(f"dependency of {c}")
        stores = [s for s in decl.state_stores if s]
        for s in sql_files:
            try:
                text = textio.decode_outside(reader.read_file(repo / s))
            except OSError:
                continue
            for store in stores:
                if re.search(r"\b" + re.escape(store) + r"\b", text, re.IGNORECASE):
                    watched.add(s)
                    reasons.setdefault(s, set()).add(f"sql state store {store}")
        for c in sorted(code_files):
            try:
                text = textio.decode_outside(reader.read_file(repo / c))
            except OSError:
                continue
            for name in SQL_NAME.findall(text):
                base = PurePosixPath(name).name
                for s in sql_files:
                    if s == name or PurePosixPath(s).name == base:
                        watched.add(s)
                        reasons.setdefault(s, set()).add(f"sql named by {c}")
        out.watched[decl.name] = watched
        out.reasons[decl.name] = reasons
    return out


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _block(lines: list[str], start: int, indent: int) -> list[str]:
    """lines after start that are deeper than indent (blank lines kept)."""
    out = []
    for line in lines[start + 1:]:
        if line.strip() and _indent(line) <= indent:
            break
        out.append(line)
    return out


def _items(block: list[str]) -> tuple[str, ...]:
    out = []
    for line in block:
        t = line.strip()
        if t.startswith("- "):
            out.append(_unquote(t[2:].split(" #")[0]))
    return tuple(out)


def _inline_items(value: str) -> tuple[str, ...]:
    value = value.split(" #")[0].strip()
    if value.startswith("[") and value.endswith("]"):
        return tuple(_unquote(v) for v in value[1:-1].split(",") if v.strip())
    return (_unquote(value),) if value else ()


def _load_test_select_rules(repo: Path | None, workflow_text: str) -> tuple[str, dict[str, tuple[str, ...]]]:
    """Load [[rule]] job -> path patterns from ci/test-select.toml when referenced or paired with ci-core."""
    if repo is None:
        return "", {}
    candidates = list(dict.fromkeys(TEST_SELECT_REF.findall(workflow_text)))
    if not candidates and ("ci-core.yml" in workflow_text or "outputs.plan" in workflow_text):
        candidates = ["ci/test-select.toml"]
    for rel in candidates:
        path = repo / rel
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(textio.decode_outside(reader.read_file(path)))
        except (OSError, tomllib.TOMLDecodeError):
            return rel, {}
        rules = data.get("rule", [])
        if not isinstance(rules, list):
            return rel, {}
        by_job: dict[str, list[str]] = {}
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            r_paths = rule.get("paths", [])
            r_jobs = rule.get("jobs", [])
            if not isinstance(r_paths, list) or not isinstance(r_jobs, list):
                continue
            clean_paths = [p for p in r_paths if isinstance(p, str) and p]
            for j in r_jobs:
                if isinstance(j, str) and j:
                    by_job.setdefault(j, []).extend(clean_paths)
        return rel, {j: tuple(dict.fromkeys(ps)) for j, ps in by_job.items() if ps}
    return "", {}


def workflow_triggers(text: str, rel: str, jobs_wanted: tuple[str, ...],
                      repo: Path | None = None) -> list[PathFilter]:
    """path filters of one workflow: on.<event>.paths / paths-ignore, selector jobs, or test-select.toml."""
    lines = text.splitlines()
    out: list[PathFilter] = []
    found = False
    for i, line in enumerate(lines):
        if _indent(line) == 0 and line.split(":")[0].strip("'\"") == "on":
            rest = line.split(":", 1)[1].strip() if ":" in line else ""
            if rest and not rest.startswith("#"):
                break  # on: push or on: [push, pull_request]: no path filter
            on_block = _block(lines, i, 0)
            event = ""
            for j, sub in enumerate(on_block):
                if not sub.strip():
                    continue
                ind = _indent(sub)
                t = sub.strip()
                if ind == 2 and t.startswith("- "):
                    event = ""
                    continue
                if ind == 2 and ":" in t:
                    event = t.split(":", 1)[0].strip("'\" ")
                    continue
                if event in EVENTS and ind >= 4 and (t.startswith("paths:") or t.startswith("paths-ignore:")):
                    key, _, value = t.partition(":")
                    items = _inline_items(value) if value.strip() else _items(_block(on_block, j, ind))
                    found = True
                    if key == "paths":
                        out.append(PathFilter(rel, f"on.{event}.paths", tuple(items)))
                    else:
                        same = [k for k, tr in enumerate(out)
                                if tr.workflow == rel and tr.where == f"on.{event}.paths"]
                        if same:
                            old = out[same[0]]
                            out[same[0]] = PathFilter(rel, old.where, old.patterns, tuple(items))
                        else:
                            # paths-ignore alone: an ignored derived file never triggers the run
                            out.append(PathFilter(rel, f"on.{event}.paths-ignore", None, tuple(items)))
            break
    jobs: dict[str, list[str]] = {}
    for i, line in enumerate(lines):
        if _indent(line) == 0 and line.startswith("jobs:"):
            name = ""
            for sub in _block(lines, i, 0):
                if sub.strip() and _indent(sub) == 2 and sub.strip().endswith(":"):
                    name = sub.strip()[:-1].strip("'\"")
                    jobs[name] = []
                elif name:
                    jobs[name].append(sub)
            break

    select_rel, select_rules = _load_test_select_rules(repo, text)
    matched_jobs: set[str] = set()

    for name, body in jobs.items():
        if jobs_wanted and name not in jobs_wanted:
            continue
        text_body = "\n".join(body)
        if OUTPUT_WRITE.search(text_body) and RUN_FLAG.search(text_body):
            found = True
            matched_jobs.add(name)
            pats, dynamic = _selector_patterns(text_body)
            if dynamic or not pats:
                out.append(PathFilter(rel, f"jobs.{name}", None,
                                      uncertain=dynamic or "selector job has no readable path patterns"))
            else:
                out.append(PathFilter(rel, f"jobs.{name}", pats))
            continue
        if select_rules and name in select_rules and (jobs_wanted or PLAN_JOB.search(text_body)):
            found = True
            matched_jobs.add(name)
            out.append(PathFilter(rel, f"{select_rel}:{name}", select_rules[name]))

    if jobs_wanted:
        unmatched = [j for j in jobs_wanted if j not in matched_jobs]
        if unmatched:
            missing = [j for j in unmatched if j not in jobs]
            present = [j for j in unmatched if j in jobs]
            if missing:
                out.append(PathFilter(rel, "jobs", None, uncertain=f"job(s) not found: {', '.join(missing)}"))
            if present:
                out.append(PathFilter(rel, "jobs", None,
                                      uncertain=f"named job is not a readable path selector: {', '.join(present)}"))
    elif not found:
        out.append(PathFilter(
            rel, "workflow", None,
            uncertain="no readable path filter or selector job found (declare [ci] jobs or on.<event>.paths)",
        ))
    return out


def _selector_patterns(scripts: str) -> tuple[tuple[str, ...], str]:
    pats = []
    for a, b in STRING.findall(scripts):
        lit = a or b
        if lit in ("true", "false") or not PATHLIKE.match(lit):
            continue
        if "/" in lit or "." in lit or "*" in lit:
            if lit.startswith("-") or lit.endswith("="):
                continue
            pats.append(lit)
    dynamic = ""
    if re.search(r"patterns\s*\+=|\.extend\(|os\.environ\[?\.?(get\()?\s*\[?[\"']PATTERNS", scripts):
        dynamic = "selector builds its patterns dynamically"
    return tuple(dict.fromkeys(pats)), dynamic


def triggers(repo: Path, ci: mf.CiDecl) -> list[PathFilter]:
    if ci.workflows:
        paths = [repo / w for w in ci.workflows]
    else:
        wf = repo / ".github" / "workflows"
        paths = sorted([*wf.glob("*.yml"), *wf.glob("*.yaml")]) if wf.is_dir() else []
    if not paths:
        return [PathFilter("", "workflows", None, uncertain="no workflow file found")]
    out: list[PathFilter] = []
    for path in paths:
        rel = path.relative_to(repo).as_posix()
        if not path.is_file():
            out.append(PathFilter(rel, "workflow", None, uncertain="workflow file missing"))
            continue
        try:
            text = textio.decode_outside(reader.read_file(path))
        except OSError:
            out.append(PathFilter(rel, "workflow", None, uncertain="workflow unreadable"))
            continue
        out += workflow_triggers(text, rel, ci.jobs, repo=repo)
    return out


def selects(trigger: PathFilter, path: str) -> bool:
    if trigger.patterns is None:
        hit = True
    else:
        hit = any(fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(path, p.rstrip("/") + "/**")
                  for p in trigger.patterns)
    if hit and trigger.ignore and any(fnmatch.fnmatchcase(path, p) for p in trigger.ignore):
        return False
    return hit


def check(repo: Path, manifest: mf.Manifest, manifest_path: str) -> tuple[list[Finding], Derived, list[PathFilter]]:
    derived = derive(repo, manifest, manifest_path)
    if not derived.watched:
        return list(derived.uncertain), derived, []
    trigs = triggers(repo, manifest.ci)
    findings = list(derived.uncertain)
    for t in trigs:
        if t.uncertain:
            findings.append(Finding("-", t.workflow or "workflows", t.where, "a readable path filter",
                                    t.uncertain, Status.TOOL_ERROR))
    live = [t for t in trigs if not t.uncertain]
    for protocol, files in sorted(derived.watched.items()):
        for f in sorted(files):
            if live and not any(selects(t, f) for t in live):
                why = ", ".join(sorted(derived.reasons.get(protocol, {}).get(f, ())))
                findings.append(Finding(protocol, f, "ci trigger", "selected by a workflow path filter",
                                        f"missed ({why})", Status.COUNTEREXAMPLE))
    return findings, derived, trigs


@dataclass
class CiOutcome:
    findings: list[Finding]
    log: str
    exit: Exit
    summary: RunSummary


def run_check_ci(repo: Path, manifest_path: str) -> CiOutcome:
    from rco.core.output import UsageError
    path = repo / manifest_path
    if not path.is_file():
        raise UsageError(f"manifest not found: {manifest_path} (add a declarative conformance.toml "
                         "or pass --manifest FILE)")
    try:
        manifest = mf.loads(textio.decode_outside(reader.read_file(path)))
    except mf.ManifestError as e:
        raise UsageError(f"{manifest_path}: {e}") from None
    findings, derived, trigs = check(repo, manifest, manifest_path)
    summary = RunSummary()
    summary.checked = sorted(derived.watched)
    summary.failed = sum(1 for f in findings if f.status is not Status.TOOL_ERROR)
    summary.tool_errors = sum(1 for f in findings if f.status is Status.TOOL_ERROR)
    lines = [f"manifest: {manifest_path}",
             *(f"trigger: {t.workflow} {t.where}: "
               + (t.uncertain or ("no path filter (always runs)" if t.patterns is None
                                  else f"{len(t.patterns)} pattern(s)")) for t in trigs)]
    for protocol, files in sorted(derived.watched.items()):
        lines.append(f"{protocol}: {len(files)} watched file(s)")
        for f in sorted(files):
            lines.append(f"  {f}: {', '.join(sorted(derived.reasons.get(protocol, {}).get(f, ())))}")
    lines += [f.markdown() for f in findings]
    return CiOutcome(findings, "\n".join(lines) + "\n", Exit.FINDINGS if findings else Exit.OK, summary)


def render_ci(outcome: CiOutcome, fmt: str) -> str:
    import json
    if fmt == "json":
        body = {"schema": "rco.conform.check-ci/1", "ok": outcome.exit == Exit.OK,
                "failures": [f.to_dict() for f in outcome.findings]}
        return json.dumps(body, separators=(",", ":"), sort_keys=True) + "\n"
    return "".join(f.markdown() + "\n" for f in outcome.findings)


def run_cli(repo: Path, manifest_path: str, fmt: str, out: Path | None, log: Path | None) -> Exit:
    import time
    from rco.conform import traces
    from rco.core.output import write_atomic
    start = time.perf_counter()
    outcome = run_check_ci(repo, manifest_path)
    text = render_ci(outcome, fmt)
    if out is None:
        textio.Output.stdout(text)
    else:
        write_atomic(Path(out), textio.encode_outside(text))
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        textio.Output.write_file(log, outcome.log)
    record = traces.run_record(outcome.summary, (time.perf_counter() - start) * 1000, int(outcome.exit))
    record["cmd"] = "rco conform check-ci"
    traces.write_run_record(record)
    return outcome.exit
