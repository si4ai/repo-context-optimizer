"""Planned impact: callers, files, and selected tests for planned symbols (card 1585).

Uses the import graph (rco.ci.affected) and symbol reach/taint logic
(rco.ci.nodes) without requiring a git diff. Planned symbol names become the
taint seed instead of change() output; names that match nothing or match more
than one definition are reported rather than guessed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from rco.ci import affected, nodes
from rco.core import gitread, imports, textio
from rco.core.output import Exit, UsageError, counted

SCHEMA_TOUCH = "rco.touch.v1"


@dataclass(frozen=True, slots=True)
class SymbolDef:
    file: str
    symbol: str
    kind: str
    unit_key: str
    import_path: str | None
    unit: nodes.Unit | None

    def to_obj(self) -> dict:
        return {"file": self.file, "symbol": self.symbol, "kind": self.kind}


@dataclass(frozen=True, slots=True)
class MatchedSymbol:
    query: str
    defn: SymbolDef

    def to_obj(self) -> dict:
        return {"query": self.query, **self.defn.to_obj()}


@dataclass(frozen=True, slots=True)
class AmbiguousSymbol:
    query: str
    candidates: tuple[SymbolDef, ...]

    def to_obj(self) -> dict:
        return {"query": self.query, "candidates": [c.to_obj() for c in self.candidates]}


@dataclass(frozen=True, slots=True)
class TouchCaller:
    """A caller of a planned symbol.

    A Python caller is a unit (symbol is the caller, line is 0). A caller in any
    other language is a reference line, because those extractors record no unit
    line ranges: kind is "reference", symbol is the planned symbol it names, and
    line is where it names it.
    """

    file: str
    symbol: str
    kind: str
    line: int = 0

    def to_obj(self) -> dict:
        obj = {"file": self.file, "symbol": self.symbol, "kind": self.kind}
        if self.line:
            obj["line"] = self.line
        return obj

    def to_markdown(self) -> str:
        if self.line:
            return f"- `{self.file}:{self.line}` ({self.kind} to `{self.symbol}`)"
        return f"- `{self.file}:{self.symbol}` ({self.kind})"


@dataclass(frozen=True)
class TouchResult:
    sha: str
    queries: tuple[str, ...]
    matched: tuple[MatchedSymbol, ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[AmbiguousSymbol, ...]
    seed_files: tuple[str, ...]
    callers: tuple[TouchCaller, ...]
    files: tuple[str, ...]
    tests: tuple[str, ...]
    all_tests: tuple[str, ...]
    nodes: tuple[str, ...]
    whole: tuple[tuple[str, str], ...]
    run_all: bool
    reasons: tuple[str, ...]
    why: tuple[tuple[str, str], ...]
    cautious: bool = False


def load_symbols(symbols: Sequence[str], from_file: Path | None) -> list[str]:
    """Join positional symbols and optional --from-file lines."""
    out = [s.strip() for s in symbols if s.strip()]
    if from_file is not None:
        if not from_file.is_file():
            raise UsageError(f"symbols file not found: {from_file}")
        for raw in textio.decode_outside(textio.read_outside(from_file)).splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                out.append(line)
    if not out:
        raise UsageError("give at least one symbol name (or --from-file FILE)")
    return out


def _index_defs(head_src: Mapping[str, bytes], py_paths: Sequence[str],
                roots: frozenset[str]) -> list[SymbolDef]:
    defs: list[SymbolDef] = []
    for p in py_paths:
        m = nodes.parse_in(head_src, p, roots)
        if m is None:
            continue
        imp = nodes._import_path(p, roots)
        for key, u in m.units.items():
            if key.startswith("def:"):
                sym = key.removeprefix("def:")
                kind = "method" if "." in sym else "function"
                defs.append(SymbolDef(p, sym, kind, key, imp, u))
            elif key.startswith("class:"):
                sym = key.removeprefix("class:")
                defs.append(SymbolDef(p, sym, "class", key, imp, u))
            elif key.startswith("assign:"):
                for sym in sorted(u.binds):
                    defs.append(SymbolDef(p, sym, "assign", key, imp, u))
    return defs


def _walk_extracted(path: str, items: Sequence, prefix: str, out: list[SymbolDef]) -> None:
    from rco.core.model import CONTAINERS, Kind
    for node in items:
        if node.kind in CONTAINERS or node.kind == Kind.FILE:
            _walk_extracted(path, node.children, prefix, out)
            continue
        sym = f"{prefix}.{node.name}" if prefix else node.name
        if sym:
            out.append(SymbolDef(path, sym, node.kind.value, f"ext:{node.kind.value}:{sym}", None, None))
        if node.children:
            _walk_extracted(path, node.children, sym, out)


def _index_extracted_defs(head_src: Mapping[str, bytes], other_paths: Sequence[str]) -> list[SymbolDef]:
    from rco.core.model import SourceFile
    from rco.registry import lang_of, pick
    defs: list[SymbolDef] = []
    for p in other_paths:
        lang = lang_of(p)
        if not lang:
            continue
        data = head_src.get(p)
        if data is None:
            continue
        spec = pick(lang)
        src = SourceFile(path=p, blob="", data=data)
        _walk_extracted(p, spec.extractor.extract(src), "", defs)
    return defs


def _split_query(query: str) -> tuple[str | None, str]:
    if "::" in query:
        qual, name = query.split("::", 1)
        return qual.strip(), name.strip()
    if ":" in query:
        qual, name = query.split(":", 1)
        return qual.strip(), name.strip()
    return None, query.strip()


def _matches_qualifier(defn: SymbolDef, qual: str) -> bool:
    norm = qual.removeprefix("./")
    return defn.file == norm or defn.import_path == qual


def _resolve_queries(queries: Sequence[str], defs: Sequence[SymbolDef]):
    matched: list[MatchedSymbol] = []
    unmatched: list[str] = []
    ambiguous: list[AmbiguousSymbol] = []
    for q in queries:
        qual, name = _split_query(q)
        pool = [d for d in defs if _matches_qualifier(d, qual)] if qual is not None else defs
        if "." in name:
            hits = [d for d in pool if d.symbol == name]
        else:
            hits = [d for d in pool if d.symbol == name]
            if not hits:
                hits = [d for d in pool if d.kind == "method" and d.symbol.rsplit(".", 1)[-1] == name]
        # Drop duplicate (file, symbol, unit_key)
        seen_keys: set[tuple[str, str, str]] = set()
        uniq: list[SymbolDef] = []
        for h in sorted(hits, key=lambda d: (d.file, d.symbol, d.unit_key)):
            k = (h.file, h.symbol, h.unit_key)
            if k not in seen_keys:
                seen_keys.add(k)
                uniq.append(h)
        if not uniq:
            unmatched.append(q)
        elif len(uniq) == 1:
            matched.append(MatchedSymbol(q, uniq[0]))
        else:
            ambiguous.append(AmbiguousSymbol(q, tuple(uniq)))
    return tuple(matched), tuple(unmatched), tuple(ambiguous)


def _unit_label(key: str) -> tuple[str, str]:
    if key.startswith("def:"):
        sym = key.removeprefix("def:")
        return sym, ("method" if "." in sym else "function")
    if key.startswith("class:"):
        return key.removeprefix("class:"), "class"
    if key.startswith("assign:"):
        return key.removeprefix("assign:"), "assign"
    return key, "unit"


def _select_and_callers(matched: Sequence[MatchedSymbol], tests: Sequence[str],
                        files: Sequence[str], head_src: Mapping[str, bytes],
                        head_paths: Sequence[str], roots: frozenset[str],
                        cautious: bool) -> tuple[nodes.Nodes, tuple[TouchCaller, ...]]:
    """Run nodes.py's exact taint + test-picking pipeline from planned symbol seeds."""
    names: set[str] = set()
    methods: set[str] = set()
    qualified: set[str] = set()
    seed_from: dict[str, set[str]] = {}
    local: dict[str, set[str]] = {}
    own_classes: dict[str, frozenset[str]] = {}
    marked: set[str] = set()
    fixture_files: set[str] = set()
    seed_unit_keys: set[tuple[str, str]] = set()
    tests_set = set(tests)

    for ms in matched:
        d = ms.defn
        p, key, u = d.file, d.unit_key, d.unit
        seed_unit_keys.add((p, key))
        if u is None:
            continue
        if p in tests_set and p in head_src and (m := nodes.parse_in(head_src, p, roots)) is not None:
            local.setdefault(p, set()).update(nodes.taint(u.binds, [m]))
            if key.startswith("class:"):
                own_classes[p] = own_classes.get(p, frozenset()) | {d.symbol}
            if "pytestmark" in u.binds:
                marked.add(p)
        else:
            names |= u.binds
            if d.kind == "method":
                methods.add(d.symbol)
            if d.import_path is not None:
                imp = d.import_path
                cls_or_binds = u.binds | ({d.symbol.split(".", 1)[0]} if d.kind == "method" else set())
                qualified |= {f"{'.'.join(imp.split('.')[j:])}:{n}"
                              for n in cls_or_binds if not n.startswith(".")
                              for j in range(imp.count(".") + 1)}
                for n in cls_or_binds:
                    if not n.startswith(".") and (not cautious or (n.startswith("_") and not n.startswith("__"))):
                        seed_from.setdefault(n, set()).add(imp)
        if u.fixture:
            fixture_files.add(p)

    mod_paths = [(p, m) for p in files if affected._python(p) and p in head_src
                 and (m := nodes.parse_in(head_src, p, roots)) is not None]
    modules = [m for _, m in mod_paths]
    confs = {c: nodes.parse_in(head_src, c, roots) for t in tests for c in nodes._ancestor_conftests(t)
             if c in head_src}
    fx = nodes.fixture_names([*modules, *(m for m in confs.values() if m is not None)])
    for p in local:
        m = nodes.parse_in(head_src, p, roots)
        local[p] = nodes.taint(local[p], [m], fx | nodes.fixture_names([m])) if m is not None else local[p]

    every = [*modules, *(m for m in confs.values() if m is not None)]
    dotted = [nodes._import_path(p, roots) for p, _ in mod_paths]
    repo_mods = {d for q in head_src if affected._python(q) and (d := nodes._import_path(q, roots))}
    known = {d: {b for v in m.units.values() for b in v.binds}
             for d, (_, m) in zip(dotted, mod_paths) if d}

    every_py = [p for p in head_src if affected._python(p) and p not in tests_set]
    every_src = [m for p in every_py if (m := nodes.parse_in(head_src, p, roots)) is not None]
    poly = nodes.polymorphic(every_src)
    attrs = nodes.attribute_names(every_src)
    seed = nodes.seed_names(names, methods, poly, cautious) | qualified

    helpers = frozenset(i for i, (p, _) in enumerate(mod_paths) if affected.is_test(p))
    askers = helpers | frozenset(range(len(mod_paths), len(every))) | frozenset(
        i for i, (_, m) in enumerate(mod_paths) if nodes.fixture_names([m]))
    tainted = nodes.taint(seed, every, fx, poly, cautious, dotted, seed_from, attrs,
                          helpers=helpers, askers=askers)
    keyed = nodes.keyed_taint(tainted, every, fx, poly, dotted, cautious, attrs, helpers, askers)

    # Find non-test caller units reached by the tainted set.
    asked = {f for f in fx if f in tainted or "." + f in tainted}
    callers: list[TouchCaller] = []
    for i, (p, m) in enumerate(mod_paths):
        if affected.is_test(p):
            continue
        imp_map = {} if cautious else nodes._imported(m)
        for key, u in sorted(m.units.items()):
            if key.startswith("import:") or key == "module" or (p, key) in seed_unit_keys:
                continue
            if u.entries:
                hit = (bool(u.shell & tainted)
                       or bool(u.requests & asked and nodes._asks(i, askers))
                       or (cautious and any(e & tainted and not k for e, k in u.entries)))
            else:
                used = (u.uses if cautious else u.uses - u.weak) & tainted
                if imp_map:
                    used = {n for n in used if n not in imp_map
                            or any(f"{mp}:{orig}" in tainted for mp, orig in imp_map[n])}
                if u.local and not cautious:
                    used = {n for n in used if n not in u.local
                            or any(f"{mp}:{orig}" in tainted for mp, orig in u.local[n])}
                hit = bool(used) or bool(u.requests & asked and nodes._asks(i, askers))
            if hit:
                sym, kind = _unit_label(key)
                callers.append(TouchCaller(p, sym, kind))

    # Pick test nodes using the exact same logic as nodes.select_nodes.
    data = [q for q in head_paths if set(q.split("/")[:-1]) & nodes._FIXTURE_DIRS] if cautious else []
    hits: dict[tuple[str, frozenset[str]], bool] = {}

    def _named(t: str) -> str:
        m = nodes.parse_in(head_src, t, roots) if t in head_src else None
        strs = [x for u in (m.units.values() if m is not None else ()) for x in u.strs]
        out_s = [t, *strs]
        if data:
            for x in strs:
                x = x.strip("/")
                if 3 <= len(x) <= 200 and nodes._PATHISH.fullmatch(x):
                    out_s += [q for q in data if q.endswith("/" + x) or ("/" + x + "/") in "/" + q]
        return "\n".join(out_s)

    texts_named: dict[str, str] = {}
    words_named: dict[str, frozenset[str]] = {}
    expanded = nodes._reach_direct(tainted, cautious, attrs)
    reach_memo: dict[str, frozenset[str]] = {}

    def _effective(t: str) -> set[str]:
        m = nodes.parse_in(head_src, t, roots)
        own = {b for u in (m.units.values() if m is not None else ()) for b in u.binds
               if b.startswith("_") and not b.startswith("__")}
        dropped = own & tainted
        added: set[str] = set()
        for k, u in (m.units.items() if m is not None else ()):
            if k.startswith("import:") and u.module in repo_mods:
                x = k.removeprefix("import:")
                if x in tainted and x not in dropped and (
                        u.module not in known
                        or (f"{u.module}:{x}" not in tainted and x in known[u.module])):
                    dropped.add(x)
        locs: dict[str, list[tuple[str, str]]] = {}
        for k, u in (m.units.items() if m is not None else ()):
            if not k.startswith("import:"):
                for x, ps in u.local.items():
                    locs.setdefault(x, []).extend(ps)
        for x, ps in locs.items():
            if x in tainted and x not in dropped and all(p in repo_mods and (p not in known or (
                    f"{p}:{o}" not in tainted and o in known[p])) for p, o in ps):
                dropped.add(x)
        for n, ks in keyed.items():
            kkey = (t, ks)
            if kkey not in hits:
                if t not in texts_named:
                    texts_named[t] = _named(t)
                if t not in words_named:
                    words_named[t] = frozenset(nodes._WORD.findall(texts_named[t]))
                hits[kkey] = nodes.key_hits(ks, texts_named[t], words_named[t])
            if hits[kkey]:
                added.add(n)
        if m is None:
            return (tainted - dropped) | added
        got = nodes._regrow(expanded, tainted, dropped, added, cautious, attrs, reach_memo)
        return nodes.taint(got, [m], fx | nodes.fixture_names([m]), poly, cautious, attrs=attrs, closed=True)

    tfacts = nodes.file_facts_in(head_src, [
        t for t in tests if affected._python(t) and t not in marked and t not in fixture_files], roots)
    out: list[str] = []
    whole: list[tuple[str, str]] = []
    conftest_mods: dict[str, nodes.Module | None] = {}
    why: dict[str, str] = {}
    for t in tests:
        reason = None
        eff = _effective(t) if affected._python(t) and t in head_src else tainted
        if not affected._python(t) or t not in head_src:
            reason = "not a Python test file"
        elif t in marked:
            reason = "its module-level pytestmark changed, which marks every test in it"
        elif t in fixture_files:
            reason = "an autouse fixture or pytest hook changed"
        else:
            for c in nodes._ancestor_conftests(t) + [t]:
                if c != t and c not in head_src:
                    continue
                cm = conftest_mods.setdefault(c, nodes.parse_in(head_src, c, roots))
                if cm is not None and any((u.fixture or "pytestmark" in u.binds)
                                          and ((u.uses if cautious else nodes._code_uses(u)) & eff
                                               or u.requests & {x.lstrip(".") for x in eff} & fx)
                                          for u in cm.units.values()):
                    reason = f"autouse fixture, hook or pytestmark in {c} reaches a change"
                    break
        if reason is None:
            if loc := local.get(t):
                if eff is tainted:
                    eff = eff | loc
                else:
                    eff.update(loc)
            if t not in tfacts:
                tfacts.update(nodes.file_facts_in(head_src, [t], roots))
            picked, reason = nodes.pick_from_facts(t, tfacts[t], eff, fx,
                                                   own_classes.get(t, frozenset()), why, cautious)
            if reason is None:
                out += picked
                continue
        out.append(t)
        whole.append((t, reason))

    sel = nodes.Nodes(tuple(sorted(set(out))), tuple(whole), tuple(sorted(why.items())))
    return sel, tuple(callers)


def _reference_callers(target: str, matched: Sequence[MatchedSymbol], head_src: Mapping[str, bytes],
                       graph: Mapping[str, tuple[str, ...]]) -> tuple[TouchCaller, ...]:
    """Non-test files and lines that name a matched non-Python symbol (rco.core.refs).

    The Python caller pass above parses Python units only, so a symbol defined in
    TS/JS, Go, Rust, shell or another registry language would otherwise report no
    callers. refs searches the defining file, its importers, and for Go the files of
    the same package directory; the declaration itself is not a reference.
    """
    from rco.core import refs
    from rco.core.model import Map
    want = {refs.Target(ms.defn.file, ms.defn.symbol): ms.defn.symbol
            for ms in matched if ms.defn.unit is None}
    if not want:
        return ()
    found = refs.references(want, Map(sha=target, trees=()), head_src, None, graph)
    out: set[TouchCaller] = set()
    for t, locs in found.items():
        for loc in locs:
            path, _, line = loc.rpartition(":")
            if not affected.is_test(path):
                out.add(TouchCaller(path, want[t], "reference", int(line)))
    return tuple(sorted(out, key=lambda c: (c.file, c.line, c.symbol)))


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
    defs = _index_defs(head_src, py_paths, roots) + _index_extracted_defs(head_src, other_paths)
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


@dataclass(frozen=True)
class TouchReport:
    result: TouchResult
    as_list: bool = False

    def to_obj(self) -> dict:
        r = self.result
        return {
            "schema": SCHEMA_TOUCH,
            "sha": r.sha,
            "queries": list(r.queries),
            "matched": [m.to_obj() for m in r.matched],
            "unmatched": list(r.unmatched),
            "ambiguous": [a.to_obj() for a in r.ambiguous],
            "seed_files": list(r.seed_files),
            "callers": [c.to_obj() for c in r.callers],
            "files": list(r.files),
            "tests": list(r.tests),
            "all_tests": list(r.all_tests),
            "nodes": list(r.nodes),
            "whole": dict(r.whole),
            "run_all": r.run_all,
            "reasons": list(r.reasons),
            "why": dict(r.why),
            "cautious": r.cautious,
        }

    def to_markdown(self) -> str:
        r = self.result
        if self.as_list:
            return "".join(f"{n}\n" for n in r.nodes) or "\n"
        out = [f"# rco touch {r.sha[:12]}", ""]
        out += [f"## Found ({len(r.matched)})", ""]
        out += [f"- `{m.defn.file}:{m.defn.symbol}` ({m.defn.kind})" for m in r.matched] or ["- none"]
        if r.unmatched:
            out += ["", f"## Missing ({len(r.unmatched)})", ""]
            out += [f"- `{u}`" for u in r.unmatched]
        if r.ambiguous:
            out += ["", f"## Over-matched ({len(r.ambiguous)})", ""]
            for a in r.ambiguous:
                cands = ", ".join(f"`{c.file}:{c.symbol}`" for c in a.candidates)
                out.append(f"- `{a.query}`: {cands}")
        out += ["", f"## Called by ({len(r.callers)})", ""]
        out += [c.to_markdown() for c in r.callers] or ["- none"]
        out += ["", f"## Files ({len(r.files)})", ""]
        out += [f"- `{f}`" for f in r.files] or ["- none"]
        if r.run_all:
            out += ["", "**Run all tests.**", ""]
            out += [f"- {x}" for x in r.reasons]
        out += ["", f"## Tests ({len(r.tests)})", ""]
        out += [f"- `{t}`" for t in r.tests] or ["- none"]
        if not r.run_all:
            out += ["", f"## Test nodes ({len(r.nodes)})", ""]
            out += [f"- `{n}`" for n in r.nodes] or ["- none"]
            if r.whole:
                out += ["", f"## Whole file ({len(r.whole)})", ""]
                out += [f"- `{p}`: {w}" for p, w in r.whole]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        if self.result.unmatched or self.result.ambiguous:
            return Exit.FINDINGS
        return Exit.OK
