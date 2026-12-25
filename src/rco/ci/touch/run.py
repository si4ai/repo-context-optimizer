from __future__ import annotations

import time
from pathlib import Path
from typing import Mapping, Sequence
from rco.ci import affected, nodes
from rco.core import gitread, imports, textio
from rco.core.output import Exit, UsageError, counted

from .model import TouchResult
from .symbols import _index_defs, _index_extracted_defs, _index_sql_defs, _resolve_queries
from .selection import _select_and_callers, _reference_callers

def touch(repo: Path, symbols: Sequence[str], sha: str | None = None,
          ignore: Sequence[str] = (), cautious: bool = False) -> TouchResult:
    """Return callers, files, and selected tests for a planned list of symbols at SHA."""
    from rco.core import memo
    if not memo.active():
        with memo.scope():
            return touch(repo, symbols, sha, ignore, cautious)
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return touch(repo, symbols, sha, ignore, cautious)
    facts = facts_active()
    if not facts.in_batch():
        with facts.batch():
            return touch(repo, symbols, sha, ignore, cautious)

    t0 = time.perf_counter()
    target = gitread.resolve(repo, sha or "HEAD")
    he = gitread.ls_tree(repo, target)
    head_paths, head_src = affected._code_sources(repo, he)
    all_tests = tuple(sorted(p for p in head_paths if affected.is_test(p)))
    py_paths = sorted(p for p in head_src if affected._python(p))
    roots = frozenset(nodes._root(q) for q in py_paths)

    # Read-once: fetch every uncached Python blob in one batch.
    nodes.prefetch_parse(head_src, py_paths, roots)
    other_paths = sorted(p for p in head_src if not affected._python(p))
    defs = (_index_defs(head_src, py_paths, roots) + _index_extracted_defs(head_src, other_paths)
            + _index_sql_defs(repo, he, head_src))
    matched, unmatched, ambiguous = _resolve_queries(symbols, defs)

    if not matched:
        textio.Output.stderr(
            f"rco touch: 0 matched, {len(unmatched)} unmatched, {len(ambiguous)} ambiguous "
            f"in {time.perf_counter() - t0:.3f}s")
        return TouchResult(target, tuple(symbols), matched, unmatched, ambiguous,
                           (), (), (), (), all_tests, (), (), False, (), (), cautious)

    graph = imports.file_graph(head_paths, head_src, local=True)
    seed_files = tuple(sorted({ms.defn.file for ms in matched}))
    s = affected.selection(seed_files, head_paths, [graph], ignore, [head_src],
                           affected.ci_text(repo, he))

    if s.run_all:
        _, callers = _select_and_callers(matched, (), s.files, head_src, head_paths, roots, cautious)
        sel = nodes.Nodes(all_tests, ())
        tests = all_tests
        why: tuple[tuple[str, str], ...] = ()
    else:
        sel, callers = _select_and_callers(matched, s.tests, s.files, head_src, head_paths,
                                           roots, cautious)
        if cautious:
            sel = affected._cover_tests(sel, s.tests)
        picked = {n.split("::", 1)[0] for n in sel.nodes}
        tests = s.tests if cautious else tuple(
            sorted({t for t in s.tests if t in picked} | (picked & set(all_tests))))
        why = tuple(sorted({**dict(s.why), **dict(sel.why)}.items()))

    callers = (*callers, *_reference_callers(target, matched, head_src, graph))
    non_py_dependents = {f for f in s.files if not affected._python(f) and f not in all_tests}
    touched_files = tuple(sorted(set(seed_files) | {c.file for c in callers} | non_py_dependents))
    textio.Output.stderr(
        f"rco touch: {counted(len(matched), 'symbol')}, {counted(len(callers), 'caller')}, "
        f"{counted(len(touched_files), 'file')}, {counted(len(tests), 'test')}, "
        f"{counted(len(sel.nodes), 'node')} in {time.perf_counter() - t0:.3f}s")
    return TouchResult(target, tuple(symbols), matched, unmatched, ambiguous,
                       seed_files, callers, touched_files, tests, all_tests,
                       sel.nodes, sel.whole, s.run_all, s.reasons, why, cautious)
