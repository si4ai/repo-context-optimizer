"""Top-level pytest node selection across changed and affected files."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rco.ci.fn_nodes import is_fn_test, pick_fn_tests, tainted_from as fn_tainted
from rco.ci.go_nodes import is_go_test, pick_go_tests, tainted_from as go_tainted
from rco.ci.java_nodes import is_java_test, pick_java_tests, tainted_from as java_tainted
from rco.ci.js_nodes import is_js_test, pick_js_tests, tainted_from as js_tainted
from rco.ci.nodes.facts import (
    _FIXTURE_DIRS,
    _PATHISH,
    _WORD,
    _code_uses,
    _import_path,
    _names_file,
    file_facts_in,
    key_hits,
    pick_from_facts,
)
from rco.ci.nodes.model import Module, Unit
from rco.ci.nodes.parser import parse_in, prefetch_parse
from rco.ci.nodes.scans import scanned, tree_scans_in
from rco.ci.nodes.reach import (
    Change,
    _reach_direct,
    _regrow,
    _takes,
    attribute_names,
    change,
    fixture_names,
    keyed_taint,
    polymorphic,
    seed_names,
    taint,
)
from rco.ci.rust_nodes import is_rust_file, is_rust_test, pick_rust_tests, tainted_from as rust_tainted

_LANG_TESTS = (
    (is_go_test, pick_go_tests),
    (is_js_test, pick_js_tests),
    (is_java_test, pick_java_tests),
    (is_rust_test, pick_rust_tests),
    (is_fn_test, pick_fn_tests),
)

def _root(path: str) -> str:
    """The top-level module name a repo .py file is imported under (src/ layout too)."""
    parts = path.split("/")
    if parts[0] in ("src", "lib") and len(parts) > 1:
        parts = parts[1:]
    return parts[0].removesuffix(".py")


def _ancestor_conftests(path: str) -> list[str]:
    parts = path.split("/")[:-1]
    return ["/".join(parts[:i] + ["conftest.py"]) for i in range(len(parts) + 1)]


def _closure(start: Iterable[str], rev: Mapping[str, set[str]]) -> set[str]:
    seen: set[str] = set()
    work = list(start)
    while work:
        p = work.pop()
        if p not in seen:
            seen.add(p)
            work.extend(rev.get(p, ()))
    return seen


@dataclass(frozen=True, slots=True)
class Nodes:
    nodes: tuple[str, ...]  # pytest node IDs, a whole file where it fell back
    whole: tuple[tuple[str, str], ...]  # test file -> why it runs whole
    why: tuple[tuple[str, str], ...] = ()  # node ID -> why it was picked (card 1414)


def select_nodes(changed: Sequence[str], tests: Sequence[str], files: Sequence[str],
                 base_src: Mapping[str, bytes], head_src: Mapping[str, bytes],
                 rev: Mapping[str, set[str]],
                 by_path: Mapping[str, Sequence[str]] = {},
                 scans: Mapping[str, Sequence[str]] = {},
                 paths: Sequence[str] = (), cautious: bool = False,
                 declared: Mapping[str, str] = {}) -> Nodes:
    """Narrow the selected test files to node IDs; pure, for tests.

    files: changed files plus everything that imports them (the file-level reach).
    rev: imported path -> paths that import it, at BASE and HEAD.
    scans: changed path -> Python files that walk or glob its directory (tree_scans).
    paths: every path at HEAD (cautious reads the test data a test names for keys).
    declared: test file -> why a [[tests.readers]] rule names it; it runs whole (card 1626).
    cautious: widen where the name match is unsure (see docs/guide/test-selection.md):
    a plugin entry with no key of its own reaches every user of its table, a test
    matches a key also through the data files it names, and an autouse fixture's
    string arguments count as names it uses.
    """
    py = [p for p in changed if p.endswith(".py")]
    opaque: set[str] = {p for p in changed if not p.endswith(".py")}
    conf_dirs: list[str] = []  # a changed conftest.py whose change has no names: its whole directory
    names: set[str] = set()
    local: dict[str, set[str]] = {}  # a changed test file's names: no other file imports a test
    own_classes: dict[str, frozenset[str]] = {}  # a changed test file's classes with a changed body
    marked: set[str] = set()  # a changed test file whose module-level pytestmark changed
    fixture_files: set[str] = set()
    methods: set[str] = set()
    qualified: set[str] = set()
    seed_from: dict[str, set[str]] = {}
    roots = frozenset(_root(q) for src in (base_src, head_src) for q in src if q.endswith(".py"))
    tests_set = set(tests)
    from rco.ci.affected import is_test
    for p in py:
        if p not in head_src and is_test(p):
            continue  # a deleted (or renamed) test file: no code imports a test, its names reach nothing
        c = change(base_src.get(p), head_src.get(p), roots)
        # a name only imported (`from rco.core.output import UsageError` dropped) is
        # still the module's it came from; it reaches past this file only through an
        # importer that takes it from here
        kept = c.names - {n for n in c.reexports
                          if not any(_takes(src[i], p, n) for i in rev.get(p, ())
                                     for src in (base_src, head_src) if i in src)}
        if p in tests_set and p in head_src and (m := parse_in(head_src, p)) is not None:
            local[p] = taint(kept, [parse_in(head_src, p, roots) or m])
            own_classes[p] = c.classes
            if "pytestmark" in c.names:
                marked.add(p)
        else:
            names |= kept
            methods |= c.methods
            if (d := _import_path(p, roots)) is not None:
                qualified |= {f"{'.'.join(d.split('.')[j:])}:{n}"
                              for n in kept | {q.split(".", 1)[0] for q in c.methods} if not n.startswith(".")
                              for j in range(d.count(".") + 1)}
                for n in kept | {q.split(".", 1)[0] for q in c.methods}:  # a method taints its class
                    if not n.startswith(".") and (not cautious or n.startswith("_") and not n.startswith("__")):
                        seed_from.setdefault(n, set()).add(d)
        if c.opaque:
            opaque.add(p)
            if p.rsplit("/", 1)[-1] == "conftest.py":
                conf_dirs.append(p.rsplit("/", 1)[0] + "/" if "/" in p else "")
        if c.fixtures:
            fixture_files.add(p)
    # A file read by path taints the units of each Python reader that name it (a
    # constant, a helper, a test); a reader that names it outside any unit, or is
    # not Python, is opaque. The importers of the file read are not its readers.
    readers: set[str] = set()
    for p in changed:
        name = p.rsplit("/", 1)[-1]
        for r in by_path.get(p, ()):
            m = parse_in(head_src, r, roots) if r.endswith(".py") and r in head_src else None
            if m is None:
                readers.add(r)
                continue
            # named only in a comment or the module docstring: nothing runs that text
            # the direct set: a string that is the path (`"docs/BUILD.md"`, `"BUILD.md"`),
            # not prose that mentions the name ("see BUILD.md, then run ..."); --cautious
            # takes any string that holds the name
            hits = [u for u in m.units.values()
                    if any(name in t and (cautious or _names_file(t, p)) for t in u.strs)]
            if any(not u.binds for u in hits):
                readers.add(r)
            for u in hits:
                names |= u.binds
                fixture_files |= {r} if u.fixture else set()
    # A file that walks the directory a changed path lies in: the units that walk
    # it are changed in that file (its own tests only, when it is a test file).
    scan_whole: dict[str, str] = {}
    scan_binds: set[str] = set()  # names the directory scans below add to `names`
    for p in changed:
        for r in scans.get(p, ()):
            if r not in head_src:
                continue
            keys = {s.key for s in scanned(p, tree_scans_in(head_src, [r])[r])}
            m = parse_in(head_src, r, roots)
            binds = {n for k in keys if m is not None and k in m.units for n in m.units[k].binds}
            if m is None or "module" in keys:
                if r in tests_set:
                    scan_whole[r] = f"walks the directory of {p} in module-level code"
                else:
                    readers.add(r)
            elif r in tests_set:
                local.setdefault(r, set()).update(binds)
            else:
                names |= binds
                scan_binds |= binds
    read = opaque & set(by_path)  # its importers still see it (a sourced script)
    start = (opaque - read) | readers | {i for p in read for i in rev.get(p, ())}
    blind = _closure(start, rev)
    mod_paths = [(p, m) for p in files if p.endswith(".py") and p in head_src
                 and (m := parse_in(head_src, p, roots)) is not None]
    modules = [m for _, m in mod_paths]
    confs = {c: parse_in(head_src, c, roots) for t in tests for c in _ancestor_conftests(t)
             if c in head_src}
    fx = fixture_names([*modules, *(m for m in confs.values() if m is not None)])
    for p in local:
        m = parse_in(head_src, p, roots)
        local[p] = taint(local[p], [m], fx | fixture_names([m])) if m is not None else local[p]
    every = [*modules, *(m for m in confs.values() if m is not None)]
    dotted = [_import_path(p, roots) for p, _ in mod_paths]
    repo_mods = {d for q in head_src if q.endswith(".py") and (d := _import_path(q, roots))}
    known = {d: {b for v in m.units.values() for b in v.binds}
             for d, (_, m) in zip(dotted, mod_paths) if d}
    # over every Python file, not only the importers: the other classes that define a
    # method are what make a call to it polymorphic, and they do not import the change
    every_py = [p for p in head_src if p.endswith(".py") and p not in tests_set]
    prefetch_parse(head_src, every_py, roots)
    every_src = [m for p in every_py if (m := parse_in(head_src, p, roots)) is not None]
    poly = polymorphic(every_src)
    attrs = attribute_names(every_src)
    names = seed_names(names, methods, poly, cautious) | qualified
    # A directory walk (`os.walk(".")` in Django's compilemessages) makes the walking
    # unit changed. When that unit is a method, its bare method name (`.handle`, defined
    # by every management command and by GEOSFunc) then matched every `x.handle` in the
    # repo and fanned out to most tests (card 1546). In the direct set a method name
    # that is polymorphic reaches code only through its class, as for a changed method
    # (seed_names, _unit_reach), so it is dropped here.
    if not cautious:
        names -= {n for n in scan_binds if n.startswith(".") and n in poly}
    helpers = frozenset(i for i, (p, _) in enumerate(mod_paths) if is_test(p))
    askers = helpers | frozenset(range(len(mod_paths), len(every))) | frozenset(
        i for i, (_, m) in enumerate(mod_paths) if fixture_names([m]))
    tainted = taint(names, every, fx, poly, cautious, dotted, seed_from, attrs, helpers=helpers, askers=askers)
    keyed = keyed_taint(tainted, every, fx, poly, dotted, cautious, attrs, helpers, askers)
    data = [q for q in paths if set(q.split("/")[:-1]) & _FIXTURE_DIRS] if cautious else []
    hits: dict[tuple[str, frozenset[str]], bool] = {}

    def _named(t: str) -> str:
        """The text a test names keys in: its path, its strings and (cautious) the paths
        of the test data its strings name."""
        m = parse_in(head_src, t, roots) if t in head_src else None
        strs = [x for u in (m.units.values() if m is not None else ()) for x in u.strs]
        out = [t, *strs]
        if data:
            for x in strs:
                x = x.strip("/")
                if 3 <= len(x) <= 200 and _PATHISH.fullmatch(x):
                    out += [q for q in data if q.endswith("/" + x) or ("/" + x + "/") in "/" + q]
        return "\n".join(out)

    texts_named: dict[str, str] = {}
    words_named: dict[str, frozenset[str]] = {}
    # What _reach_direct makes of the tainted names, once: a test's own taint starts from
    # it less the few names that test drops (_regrow), not from a pass over every
    # tainted name per test file (card 1480).
    expanded = _reach_direct(tainted, cautious, attrs)
    reach_memo: dict[str, frozenset[str]] = {}

    def _effective(t: str) -> set[str]:
        m = parse_in(head_src, t, roots)
        # a private name the test file defines itself is its own, not a tainted
        # namesake from another module (its own changes come in through local)
        own = {b for u in (m.units.values() if m is not None else ()) for b in u.binds
               if b.startswith("_") and not b.startswith("__")}
        dropped = own & tainted  # got is tainted less dropped, plus added
        added: set[str] = set()
        # `from rco.lang.go.lex import LEXER` is go's LEXER: a tainted LEXER of another
        # module is not it (when rco follows that module: it is in `files`)
        for k, u in (m.units.items() if m is not None else ()):
            if k.startswith("import:") and u.module in repo_mods:
                x = k.removeprefix("import:")
                if x in tainted and x not in dropped and (
                        u.module not in known  # imports nothing changed
                        or (f"{u.module}:{x}" not in tainted and x in known[u.module])):
                    dropped.add(x)
        locs: dict[str, list[tuple[str, str]]] = {}  # `from a.b import n` inside a test's own code
        for k, u in (m.units.items() if m is not None else ()):
            if not k.startswith("import:"):
                for x, ps in u.local.items():
                    locs.setdefault(x, []).extend(ps)
        for x, ps in locs.items():
            if x in tainted and x not in dropped and all(p in repo_mods and (p not in known or (
                    f"{p}:{o}" not in tainted and o in known[p])) for p, o in ps):
                dropped.add(x)
        for n, ks in keyed.items():
            key = (t, ks)
            if key not in hits:
                if t not in texts_named:
                    texts_named[t] = _named(t)
                if t not in words_named:
                    words_named[t] = frozenset(_WORD.findall(texts_named[t]))
                hits[key] = key_hits(ks, texts_named[t], words_named[t])
            if hits[key]:
                added.add(n)
        # the file's own helpers (`_head_in` calls mod.scan_head_message), again: the
        # namesakes dropped above may be its own, and a file loaded by path was not
        # in taint at all
        if m is None:
            return (tainted - dropped) | added
        got = _regrow(expanded, tainted, dropped, added, cautious, attrs, reach_memo)
        return taint(got, [m], fx | fixture_names([m]), poly, cautious, attrs=attrs, closed=True)
    go_names, go_own = go_tainted(list(changed), base_src, head_src)
    js_names, js_own = js_tainted(list(changed), base_src, head_src)
    java_names, java_own = java_tainted(list(changed), base_src, head_src)
    rust_names, rust_own = rust_tainted(list(changed), base_src, head_src)
    fn_names, fn_own = fn_tainted(list(changed), files, base_src, head_src)
    lang_names = go_names | js_names | java_names | rust_names | fn_names
    lang_own = {**go_own, **js_own, **java_own, **rust_own, **fn_own}
    # each test file's facts, by blob id: those the store holds are not read, the rest
    # are read in one git call (the files the chain below runs whole need none)
    tfacts = file_facts_in(head_src, [
        t for t in tests if t.endswith(".py") and t not in scan_whole and t not in blind and t not in marked
        and t not in fixture_files and not any(t.startswith(d) for d in conf_dirs)], roots)
    out: list[str] = []
    whole: list[tuple[str, str]] = []
    conftest_mods: dict[str, Module | None] = {}
    why: dict[str, str] = {}
    for t in tests:
        reason = None
        eff = _effective(t) if t.endswith(".py") and t in head_src else tainted
        if not t.endswith(".py") or t not in head_src:
            picker = next((pick for pred, pick in _LANG_TESTS if pred(t)), None)
            if picker is not None and t in head_src:
                picked, greason = picker(t, head_src[t], lang_names | lang_own.get(t, set()),
                                         why, lang_own.get(t, set()))
                if greason is None and picked:
                    out += picked
                    continue
                reason = greason or "not a Python test file"
            else:
                reason = "not a Python test file"
        elif t in declared:
            reason = declared[t]
        elif t in scan_whole:
            reason = scan_whole[t]
        elif t in blind:
            reason = "reaches a change the name match cannot see"
        elif t in marked:
            reason = "its module-level pytestmark changed, which marks every test in it"
        elif any(t.startswith(d) for d in conf_dirs):
            reason = "a conftest.py over it changed in module-level code"
        elif t in fixture_files:
            reason = "an autouse fixture or pytest hook changed"
        else:
            for c in _ancestor_conftests(t) + [t]:
                if c != t and c not in head_src:
                    continue
                m = conftest_mods.setdefault(c, parse_in(head_src, c, roots))
                # the unit's own reach, not its name: every conftest has a pytest_configure
                if m is not None and any((u.fixture or "pytestmark" in u.binds)
                                         and ((u.uses if cautious else _code_uses(u)) & eff
                                              or u.requests & {x.lstrip(".") for x in eff} & fx)
                                         for u in m.units.values()):
                    reason = f"autouse fixture, hook or pytestmark in {c} reaches a change"
                    break
        if reason is None:
            if loc := local.get(t):  # eff is this test's own set unless it is tainted itself
                if eff is tainted:
                    eff = eff | loc
                else:
                    eff.update(loc)
            if t not in tfacts:
                tfacts.update(file_facts_in(head_src, [t], roots))
            picked, reason = pick_from_facts(t, tfacts[t], eff, fx, own_classes.get(t, frozenset()),
                                             why, cautious)
            if reason is None:
                out += picked
                continue
        out.append(t)
        whole.append((t, reason))
    # Rust unit tests live in the source file (a cfg(test) module, or a test fn).
    for p in changed:
        if is_rust_file(p) and p in head_src and not is_rust_test(p):
            picked, greason = pick_rust_tests(p, head_src[p], lang_names | lang_own.get(p, set()),
                                              why, lang_own.get(p, set()))
            if greason is None and picked:
                out += picked
    return Nodes(tuple(sorted(set(out))), tuple(whole), tuple(sorted(why.items())))
