"""test selection behind `rco tests`: the import graph at BASE and HEAD, path readers and scans, with the reason per test (split from ci/affected.py, card 1619)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rco.core.reader import BaseReader
from rco.core import gitread
from rco.ci import data_readers, fingerprint
from rco.core.modules import dir_of, glob_regex
from rco.registry import lang_of, pick

from rco.ci.affected.path_classes import (
    ci_infra,
    is_code,
    is_doc,
    is_infra,
    is_test,
    unread_contract,
)
from rco.ci.affected.path_readers import readers_by_path, scanners


@dataclass(frozen=True, slots=True)
class Selection:
    files: tuple[str, ...]
    tests: tuple[str, ...]
    run_all: bool
    reasons: tuple[str, ...]
    by_path: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> code files naming it
    docs: tuple[str, ...] = ()  # changed docs no code file names: they select nothing
    scans: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> files that walk its directory
    why: tuple[tuple[str, str], ...] = ()  # selected test file -> how it reaches a change (card 1414)
    declared: tuple[tuple[str, str], ...] = ()  # test file -> the [[tests.readers]] rule that names it


@dataclass(frozen=True, slots=True)
class Affected:
    base: str
    head: str
    changed: tuple[str, ...]
    files: tuple[str, ...]  # changed files plus everything that imports them, transitively
    tests: tuple[str, ...]  # selected test files that exist at HEAD
    run_all: bool
    reasons: tuple[str, ...]  # why run_all, one line per path
    all_tests: tuple[str, ...] = ()  # every test file at HEAD (what run_all means)
    by_path: tuple[tuple[str, tuple[str, ...]], ...] = ()
    docs: tuple[str, ...] = ()
    nodes: tuple[str, ...] = ()  # pytest node IDs for the selected tests (card 1410)
    whole: tuple[tuple[str, str], ...] = ()  # test file -> why it runs whole, not by function
    scans: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> files that walk its directory
    passed: "Passed | None" = None  # --passed: the green tree used as base (rco.ci.passed)
    why: tuple[tuple[str, str], ...] = ()  # selected test file or node ID -> why (card 1414)
    cautious: bool = False  # selected with --cautious (widened where unsure)
    fingerprint: "fingerprint.Result | None" = None  # narrowed by [[tests.fingerprint]]

    @property
    def select(self) -> str:
        """What a CI job runs: "all" tests, the listed "tests", or "none"."""
        return "all" if self.run_all else "tests" if self.tests else "none"


def _reverse(graphs: Iterable[Mapping[str, tuple[str, ...]]]) -> dict[str, set[str]]:
    rev: dict[str, set[str]] = {}
    for g in graphs:
        for src, targets in g.items():
            for t in targets:
                rev.setdefault(t, set()).add(src)
    return rev


def _package_mates(graphs: Iterable[Mapping[str, tuple[str, ...]]]) -> dict[str, set[str]]:
    """File -> the other files of its package, for a language whose files of one
    directory compile as one package (`package_scope`: Go). A Go test file sees
    every name its package declares with no import, so a change to any file of
    the package reaches it (card 1425: the Go fixture selected nothing)."""
    dirs: dict[tuple[str, str], set[str]] = {}
    for g in graphs:
        for p in g:
            lang = lang_of(p)
            if lang and pick(lang).package_scope:
                dirs.setdefault((lang, dir_of(p)), set()).add(p)
    return {p: files - {p} for files in dirs.values() for p in files}


def inert_manifests(changed: Sequence[str], be: Sequence[gitread.Entry], he: Sequence[gitread.Entry],
                    texts: Sequence[Mapping[str, bytes]], reader: BaseReader) -> frozenset[str]:
    """The changed manifests (pyproject.toml, Cargo.toml, package.json, composer.json) whose change
    touches only metadata keys (data_readers.inert_change). The verdict is kept by the two blob
    ids, so a warm run reads neither; a manifest the code sources hold is not read again."""
    names = data_readers.METADATA_MANIFESTS
    cand = [p for p in changed if p.rsplit("/", 1)[-1] in names]
    if not cand:
        return frozenset()
    blobs = ({e.path: e.blob for e in be}, {e.path: e.blob for e in he})
    cand = [p for p in cand if p in blobs[0] and p in blobs[1]]
    data: dict[str, bytes] = {}

    def prefetch(items: list) -> None:  # the manifests the code sources do not hold: one batch
        data.update(reader.read([blobs[i][p] for p in items for i in (0, 1) if p not in texts[i]]))

    def build(p: str) -> bool:
        got = [texts[i][p] if p in texts[i] else data[blobs[i][p]] for i in (0, 1)]
        return data_readers.inert_change(p, got[0], got[1])

    verdicts = reader.views("inert_manifest", {p: [p, blobs[0][p], blobs[1][p]] for p in cand}, build,
                            (data_readers.__name__,), prefetch)
    return frozenset(p for p, v in verdicts.items() if v)


def selection(changed: Sequence[str], head_paths: Sequence[str],
              graphs: Sequence[Mapping[str, tuple[str, ...]]], ignore: Sequence[str] = (),
              sources: Sequence[Mapping[str, bytes]] = (), ci: bytes = b"",
              readers: Sequence["Readers"] = (), inert: frozenset[str] = frozenset()) -> Selection:
    """Select tests for changed paths; pure, for tests. sources: code text read by path;
    ci: the CI config and Makefile text at HEAD (is_ci); readers: [[tests.readers]] and inert:
    manifests with a metadata-only change (card 1626)."""
    pats = [glob_regex(g) for g in ignore]
    kept = [p for p in changed if not any(r.fullmatch(p) for r in pats)]
    rev = _reverse(graphs)
    by_path = readers_by_path(kept, sources, head_paths)
    scans = scanners(kept, sources[-1]) if sources else {}
    # a glob or a file-kind scan reads a data file: it stands in for the file's readers (card 1626)
    vouched = data_readers.vouching_readers(kept, sources[-1]) if sources else {}
    for p, rs in vouched.items():
        scans[p] = tuple(sorted({*scans.get(p, ()), *rs}))
    at_head = set(head_paths)
    head_tests = sorted(t for t in at_head if is_test(t))
    tests: set[str] = set()
    reasons, docs = [], []
    work = [p for p in kept if is_code(p)]
    # how each file was reached: (the file it was reached from, or "", and the root reason)
    via: dict[str, tuple[str, str]] = {p: ("", "changed") for p in work}
    conf: dict[str, str] = {}
    declared: dict[str, str] = {}
    for p in kept:
        for r in by_path.get(p, ()):
            via.setdefault(r, ("", f"names {p} by path"))
        for r in vouched.get(p, ()):
            via.setdefault(r, ("", f"globs for {p}"))
        for r in scans.get(p, ()):
            via.setdefault(r, ("", f"walks the directory of {p}"))
        work.extend(by_path.get(p, ()))
        work.extend(scans.get(p, ()))  # only adds: a scan cannot vouch for a file's other readers
        name = p.rsplit("/", 1)[-1]
        infra = is_infra(p) and p not in inert
        # a declared reader never narrows test config or infra, nor rco.toml itself
        decl, dtests, problem = ((False, set(), "") if infra or p == "rco.toml"
                                 else data_readers.declared_tests(p, readers, head_tests))
        if infra:
            reasons.append(f"{p}: test config or infra, so every test may see it")
        elif problem:
            reasons.append(f"{p}: {problem}, so its readers are unknown")
        elif decl:
            tests |= dtests
            declared.update({t: f"{p} is declared read by it ([[tests.readers]])" for t in dtests})
            conf.update(declared)
        elif name == "conftest.py":
            d = dir_of(p)
            under = {t for t in at_head if is_test(t) and (d == "." or t.startswith(d + "/"))}
            tests |= under
            conf.update({t: f"{p} over it changed" for t in under})
        elif why := ci_infra(p, ci, sources[-1] if sources else {}):
            reasons.append(f"{p}: {why}, so {pick(lang_of(p)).ci_infra_why}")
        elif unread_contract(p, rev):
            reasons.append(f"{p}: a contract no code of another language reaches, so its generated code's "
                           "readers are unknown")
        elif is_code(p) or p in by_path or p in vouched:
            pass
        elif is_doc(p):
            if p not in scans:
                docs.append(p)
        else:
            reasons.append(f"{p}: not code and no code file names it, so its readers are unknown")
    package = _package_mates(graphs)
    seen: set[str] = set()
    while work:
        p = work.pop()
        if p in seen:
            continue
        seen.add(p)
        for q in sorted((rev.get(p, set()) | package.get(p, set())) - seen):
            via.setdefault(q, (p, ""))
            work.append(q)
    tests |= {p for p in seen if is_test(p) and p in at_head}
    why = {t: _why(t, via) if t in seen else conf[t] for t in tests}
    return Selection(tuple(sorted(seen)), tuple(sorted(tests)), bool(reasons),
                     tuple(sorted(reasons)), tuple(by_path.items()), tuple(sorted(docs)),
                     tuple(scans.items()), tuple(sorted(why.items())), tuple(sorted(declared.items())))


def _why(test: str, via: Mapping[str, tuple[str, str]]) -> str:
    """How a selected test reaches a change: `changed`, or the files it reaches
    through, by import or package, ending at the changed file and why it counts."""
    chain, cur = [], test
    while (step := via[cur])[0] and step[0] not in chain and step[0] != test:
        cur = step[0]
        chain.append(cur)
    root = via[cur][1]
    return root if not chain else f"reaches {' -> '.join(chain)} ({root})"


def select(changed: Sequence[str], head_paths: Sequence[str],
           graphs: Sequence[Mapping[str, tuple[str, ...]]],
           ignore: Sequence[str] = (), sources: Sequence[Mapping[str, bytes]] = (),
           ci: bytes = b"") -> tuple[tuple[str, ...], tuple[str, ...], bool, tuple[str, ...]]:
    """(files, tests, run_all, reasons) for changed paths; pure, for tests. ci is
    forwarded to selection(): without it a language's ci_infra rule never sees the CI text."""
    s = selection(changed, head_paths, graphs, ignore, sources, ci)
    return s.files, s.tests, s.run_all, s.reasons
