"""OS-dependent test selection: rco tests --os linux|windows|macos (card 1618).

Every test file at HEAD gets OS facts:

- only: the OS set the test runs on, from an explicit marker or convention on
  the test file itself (pytest.mark.windows_only, a Go //go:build tag, a Rust
  cfg, a file name such as foo_windows.go or test_darwin.py, or the
  annotation rco:os=windows|macos|linux|unix). Markers on the test file win
  over everything else.
- sensitive: the test uses, or reaches through test-side files, an API whose
  behavior differs by OS, or carries rco:os=sensitive or
  pytest.mark.os_sensitive. A production file that is built for some OS only
  makes the test-side files that import it directly OS-sensitive too.

Propagation is bounded: OS-API use spreads only from test-side files (test
files, conftest.py, files under tests/ or test/) to the test-side files that
import them. A conftest.py fixture runs around many tests, and its own OS
branches (a timeout watchdog, a temp-dir choice) are part of the harness, not
of the test, so conftest signals do not spread to the tests under it.
A production module that spawns processes (git, for one) does
not make every test that imports it OS-sensitive.

Target OS:
- linux: every test not marked windows-only or macos-only (OS-independent,
  OS-sensitive, linux-only and unix tests).
- windows: OS-sensitive tests, windows-only tests, and tests marked for a set
  that holds windows; never linux-only, macos-only or unix tests.
- macos: the same with macos.

With BASE, HEAD, --staged, --worktree or --passed, the OS set is intersected
with the tests rco tests selects for that change.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from rco.ci.affected import is_code, is_test
from rco.core import gitread, imports, textio
from rco.core.output import Exit
from rco.core.reader import BaseReader
from rco.lang.os_signals import ALL, LINUX, MACOS, UNIX, WINDOWS, scan
from rco.registry import lang_of

OSES = (LINUX, WINDOWS, MACOS)
SCHEMA_OS = "rco.tests.os/1"

_NAME_OS = {
    "windows": frozenset((WINDOWS,)), "win32": frozenset((WINDOWS,)),
    "darwin": frozenset((MACOS,)), "macos": frozenset((MACOS,)),
    "linux": frozenset((LINUX,)),
    "unix": UNIX, "posix": UNIX,
}
_NAME_RX = re.compile(r"(?:^|[_.\-])(windows|win32|darwin|macos|linux|unix|posix)"
                      r"(?:_(?:amd64|arm64|386|arm|s390x|ppc64le|ppc64|riscv64|loong64|wasm|mipsw*))?$")
_ANNOT_RX = re.compile(r"rco:os\s*=\s*(sensitive|windows|macos|darwin|linux|unix|posix)\b")
_SIDE_DIRS = ("tests", "test", "__tests__")


def _name_only(path: str) -> tuple[frozenset[str], str] | None:
    """A file name convention: foo_windows.go, foo_darwin_amd64.go, test_linux.py."""
    name = path.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name[1:] else name
    if stem.endswith("_test"):
        stem = stem[:-5]  # Go: path_windows_test.go
    m = _NAME_RX.search(stem.lower())
    if m is None:
        return None
    return _NAME_OS[m.group(1)], f"file name {name}"


def is_side(path: str) -> bool:
    """A test-side file: a test, a conftest.py, or any file under tests/, test/ or __tests__/."""
    parts = path.split("/")
    return (is_test(path) or parts[-1] == "conftest.py"
            or any(p in _SIDE_DIRS for p in parts[:-1]))


class OsSignalReader(BaseReader):
    """The view of one file that OS selection needs: its own OS signals, kept by blob id and path."""

    name = "os_signals"
    version = "1"
    code = (__name__, "rco.lang.os_signals")

    def parts(self, sources, path):
        return [path, sources.blob(path), self.version]

    def build(self, path, data):
        text = textio.decode_outside(data, strip_bom=True)
        lang = lang_of(path)
        sens, only = scan(lang, text) if lang else ([], [])
        sets = [sorted(s) for s, _ in only]
        reasons = [r for _, r in only]
        named = _name_only(path)
        if named is not None:
            sets.append(sorted(named[0]))
            reasons.append(named[1])
        for m in _ANNOT_RX.finditer(text):
            tag = m.group(1)
            if tag == "sensitive":
                sens.append("rco:os=sensitive")
            else:
                sets.append(sorted(_NAME_OS[tag]))
                reasons.append(f"rco:os={tag}")
        return {"sensitive": sens, "only": sets, "only_why": reasons}


@dataclass
class OsFacts:
    sensitive: dict[str, str] = field(default_factory=dict)  # file -> reason
    only: dict[str, tuple[frozenset[str], str]] = field(default_factory=dict)  # file -> (OS set, reason)


def file_facts(sources, paths: Sequence[str]) -> OsFacts:
    """Each code file's own OS signals, from the cached view (a stored blob is not read)."""
    out = OsFacts()
    if hasattr(sources, "reader"):
        got = sources.reader.like(OsSignalReader).get(sources, paths)
    else:
        plain = OsSignalReader(None)
        got = {p: plain.build(p, sources[p]) for p in paths}
    for p, v in got.items():
        if v["sensitive"]:
            out.sensitive[p] = v["sensitive"][0]
        if v["only"]:
            s = ALL.intersection(*(frozenset(x) for x in v["only"]))
            if not s:  # markers that contradict each other: treat as OS-sensitive
                out.sensitive.setdefault(p, "markers disagree: " + ", ".join(v["only_why"]))
            elif s != ALL:
                out.only[p] = (s, v["only_why"][0])
    return out


@dataclass(frozen=True)
class TestOs:
    path: str
    only: frozenset[str] | None  # None: not restricted
    why_only: str
    sensitive: str  # "" when not OS-sensitive

    def runs_on(self, os_name: str) -> bool:
        if self.only is not None and os_name not in self.only:
            return False
        if os_name == LINUX:
            return True
        if self.only is not None:
            return True  # restricted to a set that holds this OS
        return bool(self.sensitive)

    def kind(self) -> str:
        if self.only is not None:
            if len(self.only) == 1:
                return f"{next(iter(self.only))}-only"
            return "unix"
        return "os-sensitive" if self.sensitive else "os-independent"


def classify(paths: Sequence[str], graph: Mapping[str, tuple[str, ...]], facts: OsFacts) -> list[TestOs]:
    """Every test file's OS facts, with bounded propagation over the import graph."""
    side = {p for p in paths if is_side(p)}
    rev: dict[str, set[str]] = {}
    for src, targets in graph.items():
        for t in targets:
            rev.setdefault(t, set()).add(src)
    seeds: dict[str, str] = {}  # test-side file -> why it is OS-dependent
    for p in sorted(side):
        if p in facts.sensitive:
            seeds[p] = facts.sensitive[p]
        elif p in facts.only:
            seeds[p] = facts.only[p][1]
    # production files built for some OS only: their direct test-side importers are sensitive
    for p, (_s, why) in sorted(facts.only.items()):
        if p in side:
            continue
        for imp in sorted(rev.get(p, ())):
            if imp in side and imp not in seeds:
                seeds[imp] = f"imports {p} ({why})"
    reached: dict[str, str] = dict(seeds)
    stack = sorted(seeds)
    while stack:
        x = stack.pop()
        for y in sorted(rev.get(x, ())):
            if y in side and y not in reached:
                reached[y] = (f"imports {x} ({seeds[x]})" if x in seeds
                              else f"imports {x}, which {reached[x]}")
                stack.append(y)
    out = []
    for t in sorted(p for p in paths if is_test(p)):
        only = facts.only.get(t)
        sens = ""
        if t in reached:
            sens = reached[t] if reached[t].startswith("imports") else f"direct: {reached[t]}"
        out.append(TestOs(t, only[0] if only else None, only[1] if only else "", sens))
    return out


def _why(t: TestOs) -> str:
    if t.only is not None:
        base = f"{t.kind()} ({t.why_only})"
        return base + (f"; {t.sensitive}" if t.sensitive else "")
    if t.sensitive:
        return f"os-sensitive: {t.sensitive}"
    return "os-independent"


@dataclass
class OsResult:
    os: str
    head: str
    tests: tuple[str, ...]
    nodes: tuple[str, ...]
    all_tests: tuple[str, ...]
    why: dict[str, str]
    counts: dict[str, int]
    diff: dict | None = None
    explain: bool = False
    as_list: bool = False

    def to_obj(self) -> dict:
        obj = {"schema": SCHEMA_OS, "os": self.os, "head": self.head,
               "tests": list(self.tests), "nodes": list(self.nodes),
               "select": "tests" if self.tests else "none",
               "all_tests": list(self.all_tests), "counts": dict(self.counts),
               "why": dict(self.why)}
        if self.diff is not None:
            obj["diff"] = self.diff
        return obj

    def to_markdown(self) -> str:
        if self.as_list:
            return "".join(f"{n}\n" for n in self.nodes) or "\n"
        c = self.counts
        out = [f"# rco tests --os {self.os} ({self.head[:12]})", "",
               f"{len(self.tests)} of {len(self.all_tests)} test files run on {self.os}"
               + (" (intersected with the change)" if self.diff is not None else "") + ".", "",
               "classes over all test files: "
               + ", ".join(f"{k} {c.get(k, 0)}" for k in (
                   "os-independent", "os-sensitive", "linux-only", "windows-only", "macos-only", "unix"))
               + ".", ""]
        if self.diff is not None and self.diff.get("run_all"):
            out += ["The change makes rco tests run every test, so every test of this OS is listed.", ""]
        out += [f"## tests ({len(self.tests)})", ""]
        for t in self.tests:
            out.append(f"- {t}" + (f": {self.why[t]}" if self.explain and t in self.why else ""))
        if not self.tests:
            out.append("- none")
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def os_select(repo: Path, os_name: str, base: str | None, head: str | None, snapshot: str | None,
              ignore: Sequence[str], passed, cautious: bool, fingerprints,
              compose: bool, explain: bool, as_list: bool) -> OsResult:
    from rco.core import memo
    from rco.store.facts import active as facts_active, scope as facts_scope
    if not memo.active():
        with memo.scope():
            return os_select(repo, os_name, base, head, snapshot, ignore, passed, cautious,
                             fingerprints, compose, explain, as_list)
    if facts_active() is None:
        with facts_scope():
            return os_select(repo, os_name, base, head, snapshot, ignore, passed, cautious,
                             fingerprints, compose, explain, as_list)
    store = facts_active()
    if not store.in_batch():
        with store.batch():
            return os_select(repo, os_name, base, head, snapshot, ignore, passed, cautious,
                             fingerprints, compose, explain, as_list)
    from rco.ci import affected
    from rco.core.diff import resolve_range
    from rco.core.sources import Sources
    t0 = time.perf_counter()
    diff_obj = None
    diff_tests: set[str] | None = None
    diff_nodes: tuple[str, ...] | None = None
    run_all = False
    if compose:
        res = affected.affected(repo, base, head, snapshot, ignore, passed, cautious=cautious,
                                fingerprints=fingerprints)
        head_sha = res.head
        diff_obj = affected.AffectedReport(res).to_obj()
        run_all = res.run_all
        diff_tests = set(res.all_tests if res.run_all else res.tests)
        diff_nodes = tuple(res.all_tests if res.run_all else res.nodes)
    else:
        _, head_sha = resolve_range(repo, None, head, snapshot)
    ents = gitread.ls_tree(repo, head_sha)
    paths = [e.path for e in ents]
    sources = Sources(repo, [e for e in ents if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
                             and is_code(e.path)])
    code = [p for p in paths if p in sources]
    graph = imports.file_graph(paths, sources, local=True)
    facts = file_facts(sources, code)
    classes = classify(paths, graph, facts)
    counts: dict[str, int] = {}
    for t in classes:
        counts[t.kind()] = counts.get(t.kind(), 0) + 1
    picked = [t for t in classes if t.runs_on(os_name)]
    if diff_tests is not None and not run_all:
        picked = [t for t in picked if t.path in diff_tests]
    tests = tuple(t.path for t in picked)
    if diff_nodes is not None and not run_all:
        keep = set(tests)
        nodes = tuple(n for n in diff_nodes if n.split("::", 1)[0] in keep)
    else:
        nodes = tests
    why = {t.path: _why(t) for t in picked}
    all_tests = tuple(t.path for t in classes)
    textio.Output.stderr(f"rco tests: --os {os_name}, {len(tests)}/{len(all_tests)} test files "
                         f"in {time.perf_counter() - t0:.3f}s")
    return OsResult(os_name, head_sha, tests, nodes, all_tests, why, counts, diff_obj, explain, as_list)


def from_args(args, repo: Path) -> "OsResult | None":
    """The --os report for `rco tests` arguments, or None when --os is not given."""
    from rco.core.output import UsageError
    if args.explain and not args.os_name:
        raise UsageError("--explain needs --os linux|windows|macos")
    if not args.os_name:
        return None
    if args.record:
        raise UsageError("--os does not combine with --record")
    from rco.core import config
    cfg = config.load(repo)
    compose = bool(args.base or args.head or args.snapshot or args.passed is not None)
    return os_select(repo, args.os_name, args.base, args.head, args.snapshot,
                     (*cfg.tests_ignore, *args.ignore), args.passed,
                     args.cautious or cfg.tests_cautious, cfg.tests_fingerprints,
                     compose, args.explain, args.as_list)
