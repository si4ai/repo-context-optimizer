from __future__ import annotations

from typing import Mapping, Sequence
from rco.ci import affected, nodes
from rco.ci.lang_taint import select_non_python_tests

from .model import MatchedSymbol, TouchCaller
from .symbols import _unit_label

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
    # seed non-Python test narrowing from matched non-Python symbols (leaf name + class name)
    non_py_seed: set[str] = set()
    for ms in matched:
        if ms.defn.unit is None:
            sym = ms.defn.symbol
            non_py_seed.add(sym.rsplit(".", 1)[-1])
            if "." in sym:
                non_py_seed.add(sym.split(".", 1)[0])
    if non_py_seed or any(not affected._python(t) for t in tests):
        non_py_out, non_py_whole = select_non_python_tests(
            tests, files, head_src, non_py_seed, {}, why, cautious,
            rust_inline_files=files,
        )
        out += non_py_out
        whole += non_py_whole
    for t in tests:
        if not affected._python(t):
            continue
        reason = None
        eff = _effective(t) if t in head_src else tainted
        if t not in head_src:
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
