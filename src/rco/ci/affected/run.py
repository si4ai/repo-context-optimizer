"""`rco tests` entry: reads BASE and HEAD, runs the selection, narrows by node and fingerprint, and reports (split from ci/affected.py, card 1619)."""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from rco.ci.nodes import Nodes, select_nodes
from rco.core.reader import BaseReader, GitSource
from rco.core import gitread, imports, textio
from rco.ci import fingerprint
from rco.core.modules import glob_regex
from rco.core.output import Exit, counted

from rco.ci.affected.path_classes import is_ci, is_code, is_test
from rco.ci.affected.selection import Affected, _reverse, inert_manifests, selection

SCHEMA_TESTS = "rco.tests/1"


def _select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans, head_paths, cautious,
                  declared):
    """select_nodes, kept by the blob ids of both source sets and every input that is not text
    (card 1582): a warm run of the same change reads no file."""
    import hashlib
    from rco.core.sources import Sources, paths_key
    if not (isinstance(base_src, Sources) and isinstance(head_src, Sources)):
        return select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans,
                            head_paths, cautious, declared)
    rest = hashlib.sha256(textio.key_bytes(repr([sorted(kept), list(tests), list(files),
                                                 sorted((k, sorted(v)) for k, v in rev.items()),
                                                 sorted(by_path.items()), sorted(scans.items()),
                                                 cautious, sorted(declared.items())]))).hexdigest()

    def compute() -> dict:
        n = select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans,
                         head_paths, cautious, declared)
        return {"nodes": list(n.nodes), "whole": [list(w) for w in n.whole],
                "why": [list(w) for w in n.why]}

    got = head_src.reader.cached("select_nodes", [rest, base_src.key(), head_src.key(), paths_key(head_paths)],
                          compute, code=("rco.ci.affected", "rco.ci.nodes"))
    return Nodes(tuple(got["nodes"]), tuple(tuple(w) for w in got["whole"]),
                 tuple(tuple(w) for w in got["why"]))


def _code_sources(repo: Path, entries: tuple[gitread.Entry, ...]):
    from rco.core.edges import is_manifest
    from rco.core.sources import Sources
    ents = [e for e in entries if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
            and (is_code(e.path) or is_manifest(e.path))]
    return [e.path for e in entries], Sources(repo, ents)  # read on first use (card 1582)


class CiTextReader(BaseReader):
    """The view of the CI config files of one revision: their joined text as hex, kept by their blob ids."""

    name = "ci_text"
    code = ("rco.ci.affected",)


def ci_text(repo: Path, entries: Sequence[gitread.Entry]) -> bytes:
    """The text of every CI config and top-level task file (is_ci) in entries, the
    HEAD text each language's ci_infra rule reads."""
    ents = [e for e in entries if is_ci(e.path)
            and e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    if not ents:
        return b""
    from typing import cast
    reader = CiTextReader(GitSource(repo))

    def compute() -> str:
        data = reader.read([e.blob for e in ents])  # through the content source
        return b"\n".join(data[e.blob] for e in ents).hex()

    # kept by the CI files' blob ids (card 1582): a warm run reads none of them
    return bytes.fromhex(cast("str", reader.cached(reader.name, [[[e.path, e.blob] for e in ents]], compute,
                                                  code=reader.code)))


def affected(repo: Path, base: str | None, head: str | None, snapshot: str | None = None,
             ignore: Sequence[str] = (), passed: Sequence[str] | None = None,
             env: "Env | None" = None, cautious: bool = False,
             fingerprints: Sequence["Fingerprint"] = (),
             readers: Sequence["Readers"] = ()) -> Affected:
    """Tests for BASE..HEAD. With passed (records of trees already tested green,
    rco.ci.passed), the diff starts at the nearest green tree instead of BASE:
    none when HEAD's tree passed, BASE when no record is usable. Only records
    from env (default: this run's, rco.ci.env.detect) count."""
    from rco.core import memo
    if not memo.active():  # base and head are mostly the same blobs: parse each once
        with memo.scope():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:  # one facts store for the run: the cut modules and edges kept by blob
        with facts_scope():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    facts = facts_active()
    if not facts.in_batch():  # one commit for the run's puts, not one per file
        with facts.batch():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    from rco.core.diff import changed_paths, resolve_range
    t0 = time.perf_counter()
    base_sha, head_sha = resolve_range(repo, base, head, snapshot)
    green = None
    fp = None
    if passed is not None:
        from rco.ci.passed import choose
        green = choose(repo, head_sha, passed, env)
        if green.tree:
            base_sha = green.tree
    be, he = gitread.ls_tree(repo, base_sha), gitread.ls_tree(repo, head_sha)
    changed = changed_paths(be, he)
    graphs, texts = [], []
    for ents in (be, he):
        paths, sources = _code_sources(repo, ents)
        graphs.append(imports.file_graph(paths, sources, local=True))
        texts.append(sources)
    head_paths = [e.path for e in he]
    s = selection(changed, head_paths, graphs, ignore, texts, ci_text(repo, he), readers,
                  inert_manifests(changed, be, he, texts, texts[1].reader))
    all_tests = tuple(sorted(p for p in head_paths if is_test(p)))
    if s.run_all:
        sel = Nodes(all_tests, ())
    else:
        pats = [glob_regex(g) for g in ignore]
        kept = [p for p in changed if not any(r.fullmatch(p) for r in pats)]
        sel = _select_nodes(kept, s.tests, s.files, texts[0], texts[1], _reverse(graphs),
                            dict(s.by_path), dict(s.scans), head_paths, cautious,
                            dict(s.declared))
        if cautious:
            sel = _cover_tests(sel, s.tests)
        elif fingerprints:
            fp = fingerprint.compare(fingerprints, repo, base_sha, head_sha, kept, set(all_tests),
                                     texts[0], texts[1])
            if fp is not None:
                sel = _by_fingerprint(sel, fp, texts[1], all_tests)
    # the direct set: a test file runs only for the tests in it that reach the change;
    # cautious (and run_all) keeps every file the import graph picked
    picked = {n.split("::", 1)[0] for n in sel.nodes}
    tests = s.tests if s.run_all or cautious else tuple(
        sorted({t for t in s.tests if t in picked} | (picked & set(all_tests))))
    why = () if s.run_all else tuple(sorted({**dict(s.why), **dict(sel.why)}.items()))
    if s.run_all:
        textio.Output.stderr(f"rco tests: {counted(len(changed), 'changed file')}, {counted(len(all_tests), 'test')} (run all) in {time.perf_counter() - t0:.3f}s")
    else:
        textio.Output.stderr(f"rco tests: {counted(len(changed), 'changed file')}, {counted(len(tests), 'test')}, {counted(len(sel.nodes), 'node')} in {time.perf_counter() - t0:.3f}s")
    from rco.core.record import note_tests
    note_tests(len(tests) if not s.run_all else len(all_tests), len(all_tests),
               s.run_all, s.reasons[0] if s.run_all and s.reasons else None)
    return Affected(base_sha, head_sha, tuple(changed), s.files, tests, s.run_all, s.reasons,
                    all_tests, s.by_path, s.docs, sel.nodes, sel.whole, s.scans, green, why, cautious,
                    fp)


def _by_fingerprint(sel: Nodes, fp: "fingerprint.Result", texts: Mapping[str, bytes],
                    all_tests: Sequence[str]) -> Nodes:
    """The selection narrowed by an output fingerprint (rco.ci.fingerprint), with the
    shared code's own tests always in it."""
    nodes = fingerprint.narrow(fp, sel.nodes, texts)
    pats = [glob_regex(g) for g in fp.own]
    files = {n.split("::", 1)[0] for n in nodes}
    own = [t for t in all_tests if t not in files and any(r.fullmatch(t) for r in pats)]
    keep = set(nodes) | set(own)
    why = "the shared code's own tests (fingerprint)"
    return Nodes((*nodes, *own), (*((t, w) for t, w in sel.whole if t in keep), *((t, why) for t in own)),
                 tuple((k, v) for k, v in sel.why if k in keep or k.split("::", 1)[0] in files))


def _cover_tests(sel: Nodes, tests: Sequence[str]) -> Nodes:
    """Every selected test file runs: one no node reached (a class attribute,
    a module-level pytestmark) runs whole, so `--list` never drops it and a
    job never goes green on zero tests for a change it was told to test."""
    seen = {n.split("::", 1)[0] for n in sel.nodes}
    missing = [t for t in tests if t not in seen]
    if not missing:
        return sel
    why = "selected, but no test function in it reached the change"
    return Nodes((*sel.nodes, *missing), (*sel.whole, *((t, why) for t in missing)), sel.why)


@dataclass(frozen=True)
class AffectedReport:
    result: Affected
    as_list: bool = False

    def to_obj(self) -> dict:
        r = self.result
        obj = {"schema": SCHEMA_TESTS, "base": r.base, "head": r.head,
                "changed": list(r.changed), "files": list(r.files), "tests": list(r.tests),
                "all_tests": list(r.all_tests),
                "run_all": r.run_all, "reasons": list(r.reasons), "select": r.select,
                "by_path": {p: list(rs) for p, rs in r.by_path}, "docs": list(r.docs),
                "nodes": list(r.nodes), "whole": dict(r.whole),
                "scans": {p: list(rs) for p, rs in r.scans}, "why": dict(r.why),
                "cautious": r.cautious,
                "fingerprint": None if r.fingerprint is None else {
                    "keys": list(r.fingerprint.keys), "changed": list(r.fingerprint.changed)}}
        if r.passed is not None:
            obj["passed"] = r.passed.to_obj()
        return obj

    def to_markdown(self) -> str:
        r = self.result
        if self.as_list:  # one node ID per line: `pytest $(rco tests --list)` or `pytest @FILE`
            return "".join(f"{p}\n" for p in r.nodes) or "\n"
        out = [f"# rco tests {r.base[:12]}..{r.head[:12]}", ""]
        if r.passed is not None:
            out += [f"Already passed: {r.passed.mode} ({r.passed.reason}).", ""]
        if r.run_all:
            out += ["**Run all tests.** The import graph cannot see who reads:", ""]
            out += [f"- {x}" for x in r.reasons] + [""]
        elif not r.tests:
            out += ["**No tests needed.** Every change is ignored or docs no code file names.", ""]
        out += [f"## Tests ({len(r.tests)})", ""]
        out += [f"- `{t}`" for t in r.tests] or ["- none"]
        if not r.run_all:
            out += ["", f"## Test nodes ({len(r.nodes)})", ""]
            out += [f"- `{n}`" for n in r.nodes] or ["- none"]
            if r.whole:
                out += ["", f"## Whole file ({len(r.whole)})", ""]
                out += [f"- `{p}`: {why}" for p, why in r.whole]
        if r.by_path:
            out += ["", f"## Read by path ({len(r.by_path)})", ""]
            out += [f"- `{p}`: named in " + ", ".join(f"`{x}`" for x in rs) for p, rs in r.by_path]
        if r.scans:
            out += ["", f"## In a scanned directory ({len(r.scans)})", ""]
            out += [f"- `{p}`: walked by " + ", ".join(f"`{x}`" for x in rs) for p, rs in r.scans]
        if r.docs:
            out += ["", f"## Docs, no tests ({len(r.docs)})", ""]
            out += [f"- `{p}`" for p in r.docs]
        out += ["", f"## Changed ({len(r.changed)})", ""]
        out += [f"- `{p}`" for p in r.changed] or ["- none"]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK
