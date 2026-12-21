"""Change diffing and name-taint propagation for pytest node selection."""
from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass, field
from typing import Iterable, Mapping, cast

from rco.ci.nodes.model import Module, Unit, _REPORT_HOOKS, _reach
from rco.ci.nodes.parser import _implicit, _parse, parse

@dataclass(frozen=True, slots=True)
class Change:
    names: frozenset[str]  # symbols bound by changed units
    fixtures: bool  # a changed unit is an autouse fixture or a pytest_ hook
    opaque: bool  # the change cannot be cut into names
    reexports: frozenset[str] = frozenset()  # of names: bound by a changed in-repo import only
    classes: frozenset[str] = frozenset()  # classes whose own body changed, outside their methods
    methods: frozenset[str] = frozenset()  # changed methods, as Class.name


def change(base: bytes | None, head: bytes | None, roots: frozenset[str] | None = None) -> Change:
    """What changed in one Python file between BASE and HEAD.

    roots: top-level module names in the repo. A changed import of any other
    module (stdlib, a dependency) changes only the units of this file that use
    it; an in-repo or relative import may be re-exported, so its name is changed.
    None treats every import as in-repo.
    """
    a = parse(base, roots) if base is not None else Module({}, False)
    b = parse(head, roots) if head is not None else Module({}, False)
    if a is None or b is None:
        return Change(frozenset(), False, True)
    names: set[str] = set()
    imported: set[str] = set()
    fixtures = False
    opaque = False
    classes: set[str] = set()
    methods: set[str] = set()
    for key in a.units.keys() | b.units.keys():
        ua, ub = a.units.get(key), b.units.get(key)
        if ua is not None and ub is not None and ua.dump == ub.dump:
            continue
        if key.startswith("def:") and "." in key:
            methods.add(key.removeprefix("def:"))
        if key == "module":
            opaque = True
            continue
        if key.startswith("class:"):
            classes.add(key.removeprefix("class:"))
        for u in (ua, ub):
            if u is None:
                continue
            if roots is not None and u.module and u.module.split(".")[0] not in roots:
                for m in (a, b):  # an outside import: its users in this file changed
                    for v in m.units.values():
                        if v.module is None and v.uses & u.binds:
                            names |= v.binds
                            fixtures = fixtures or v.fixture
                continue
            if u.module is not None:
                imported |= u.binds
                for m in (a, b):  # its users in this file changed with it
                    for v in m.units.values():
                        if v.module is None and v.uses & _reach(u.binds):
                            names |= v.binds
                            fixtures = fixtures or v.fixture
            names |= u.binds
            fixtures = fixtures or u.fixture
    own = {n for m in (a, b) for u in m.units.values() if u.module is None for n in u.binds}
    return Change(frozenset(names), fixtures, opaque, frozenset(imported - own), frozenset(classes),
                  frozenset(methods))


def _dotted(path: str) -> str:
    """The module a repo .py file is imported as (src/ layout too; a package's __init__)."""
    parts = path.removesuffix(".py").split("/")
    if parts[0] in ("src", "lib") and len(parts) > 1:
        parts = parts[1:]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _takes(text: bytes, path: str, name: str) -> bool:
    """Whether a file may take name from the module at path: `from mod import name`
    or `*` (a relative import counts: it is not resolved), or `x.name` (any
    attribute: the match is by name)."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return True
    mod = _dotted(path)
    for n in ast.walk(tree):
        if (isinstance(n, ast.ImportFrom) and (n.level or n.module == mod)
                and any(a.name in (name, "*") for a in n.names)):
            return True
        if isinstance(n, ast.Attribute) and n.attr == name:
            return True
    return False


def fixture_names(modules: Iterable[Module]) -> set[str]:
    return {n.lstrip(".") for m in modules for u in m.units.values() if u.provides for n in u.binds}


def polymorphic(modules: Iterable[Module]) -> frozenset[str]:
    """Method names (`.extract`) that two or more classes define: a call `x.extract()`
    runs whichever class x is, so a change to one of them reaches the callers only
    through code that names that class (it built x, or passed the class on)."""
    seen: dict[str, set[tuple[int, str]]] = {}
    for m in modules:
        for k in m.units:
            if k.startswith("def:") and "." in k:
                cls, name = k.removeprefix("def:").split(".", 1)
                seen.setdefault("." + name, set()).add((id(m), cls))
    return frozenset(n for n, c in seen.items() if len(c) >= 2 or n in _BUILTIN_METHODS)


# `x.get()` may be a dict's as well as a repo class's: a method named like a builtin
# type's is polymorphic even when one repo class defines it
_BUILTIN_METHODS = frozenset("." + n for t in (dict, list, set, str, bytes, tuple, int, float,
                                               frozenset, object, type(iter(())), BaseException)
                             for n in dir(t) if not (n.startswith("__") and n.endswith("__")))


def attribute_names(modules: Iterable[Module]) -> frozenset[str]:
    """Attribute names (`.source`) some class defines: a method, a class field, a
    `self.x = ...`. A use `x.source` is likely that one, not a module function `source`."""
    return frozenset(a for m in modules for u in m.units.values()
                     for a in (*u.attrs, *(b for b in u.binds if b.startswith("."))))


def _reach_direct(binds: Iterable[str], cautious: bool, attrs: frozenset[str] = frozenset()) -> set[str]:
    """_reach, except in the direct set a module-level name is not reached as the
    attribute `.name` when a class defines that attribute (attrs) or it is the name of
    a builtin method (`index`, `get`):
    `s.index(x)` on a str is not a call of a module function `index`. It is reached as
    the bare name, as `a.b.mod:name` (an attribute of an imported module, see
    _qualified) and as `?name` (an attribute of a module imported by a relative path)."""
    if cautious:
        return _reach(binds)
    return {u for b in binds for u in (
        (b,) if b.startswith(".") else
        (b, "?" + b) if "." + b in _BUILTIN_METHODS or "." + b in attrs else (b, "?" + b, "." + b))}


def _regrow(expanded: set[str], tainted: set[str], dropped: set[str], added: set[str],
            cautious: bool, attrs: frozenset[str],
            memo: dict[str, frozenset[str]] | None = None) -> set[str]:
    """_reach_direct((tainted - dropped) | added), a new set, from expanded =
    _reach_direct(tainted) (dropped is within tainted): expanded less what only a
    dropped name made, plus what an added name makes. The work follows dropped and added,
    not the size of tainted."""
    memo = {} if memo is None else memo

    def reach_of(name: str) -> frozenset[str]:
        if name not in memo:
            memo[name] = frozenset(_reach_direct((name,), cautious, attrs))
        return memo[name]

    def kept(c: str) -> bool:
        return c in added or (c in tainted and c not in dropped)

    got = set(expanded)
    gone: set[str] = set()
    for d in dropped - added:
        gone |= reach_of(d)
    got -= gone
    # a name made by a dropped one is also made by its `?`/`.` stem when that is kept
    got |= {e for e in gone for c in ((e, e[1:]) if e[:1] in ("?", ".") else (e,))
            if kept(c) and e in reach_of(c)}
    for n in added:
        got |= reach_of(n)
    return got


def _unit_reach(u: Unit, poly: frozenset[str], cautious: bool = True,
                attrs: frozenset[str] = frozenset(), helper: bool = False) -> set[str]:
    """What a tainted unit taints: its binds, but a method of a polymorphic name taints
    its class instead (see polymorphic). In the direct set so does a method of a private
    class, or of a class in a test file (helper): code reaches such an instance only
    through the code that names the class, and the bare `.name` would match every
    `x.name` in the repo (card 1518: `World.need` matched `args.need`)."""
    if u.key.startswith("def:") and "." in u.key:
        cls, name = u.key.removeprefix("def:").split(".", 1)
        if "." + name in poly or (not cautious and (helper or _private_class(cls))):
            return _reach((u.binds - {"." + name}) | {cls})
    return _reach_direct(u.binds, cautious, attrs)


def _collected_only(u: Unit) -> bool:
    """A test function or Test class: pytest collects it and no code calls it, so its
    name tainted would only pick a same-named test in another file (pick_from_facts
    selects the test itself from the file's own units)."""
    return all(re.fullmatch(r"\.?(test_\w*|Test\w*)", b) for b in u.binds)


def _private_class(cls: str) -> bool:
    return cls.startswith("_") and not cls.startswith("__")


def seed_names(names: Iterable[str], methods: Iterable[str], poly: frozenset[str],
               cautious: bool = True) -> set[str]:
    """Changed names with each changed method of a polymorphic name as its class; in
    the direct set also each method of a private class (`_Parser.next`: an instance
    reaches code outside its module only through the code that makes it)."""
    out = set(names)
    for qual in methods:
        cls, name = qual.split(".", 1)
        if "." + name in poly or (not cautious and _private_class(cls)):
            out.discard("." + name)
            out.add(cls)
    return out


def _qualified(u: Unit, dotted: Sequence[str | None], i: int) -> set[str]:
    """`a.b:NAME` for each module-level NAME u binds in module a.b (see taint), and
    `b:NAME`: the module may be imported from below its root (`app.models` for
    backend/app/models.py)."""
    return _qualified_names(u.binds, dotted, i)


def _qualified_names(binds: Iterable[str], dotted: Sequence[str | None], i: int) -> set[str]:
    d = dotted[i] if i < len(dotted) else None
    if not d:
        return set()
    parts = d.split(".")
    return {f"{'.'.join(parts[j:])}:{b}" for b in binds if not b.startswith((".", "?"))
            for j in range(len(parts))}


def _units(modules: Sequence[Module], poly: frozenset[str], cautious: bool, attrs: frozenset[str],
           dotted: Sequence[str | None], helpers: frozenset[int]) -> list[tuple[int, Unit, set[str]]]:
    """(module index, unit, what it taints) for taint and keyed_taint. A method that
    taints its class (see _unit_reach) also taints `a.b:Class`, so a test file that
    imports the class from its module still sees it."""
    out = []
    for i, m in enumerate(modules):
        for u in m.units.values():
            if u.binds and not _collected_only(u):
                r = _unit_reach(u, poly, cautious, attrs, i in helpers)
                out.append((i, u, r | _qualified(u, dotted, i) | _qualified_names(r - u.binds, dotted, i)))
    return out


def _own(m: Module, cautious: bool = True) -> set[str]:
    """Names a module defines itself, not by import: a use of one there is that
    module's own, never a namesake's in another module. Private names (`_x`); in the
    direct set every module-level name."""
    return {b for k, u in m.units.items() if not k.startswith("import:") for b in u.binds
            if (b.startswith("_") if cautious else not b.startswith("."))
            and not b.startswith("__")}


def _imported(m: Module) -> dict[str, list[tuple[str, str]]]:
    """A name an import binds -> the (module path, name there) it takes: `from a.b import
    n as k` gives k -> (a.b, n). A relative import (path unknown here) is left out."""
    out: dict[str, list[tuple[str, str]]] = {}
    for k, u in m.units.items():
        if k.startswith("import:") and u.module:
            for b in u.binds:
                out.setdefault(b, []).extend((u.module, o) for o in ((u.uses - u.binds) or {b}))
    return out


def _asks(i: int, askers: frozenset[int] | None) -> bool:
    return askers is None or i in askers


def taint(seed: Iterable[str], modules: Iterable[Module], fixtures: set[str] | None = None,
          poly: frozenset[str] = frozenset(), cautious: bool = True,
          dotted: Sequence[str | None] = (),
          seed_from: Mapping[str, Iterable[str]] = {},
          attrs: frozenset[str] = frozenset(), closed: bool = False,
          helpers: frozenset[int] = frozenset(),
          askers: frozenset[int] | None = None) -> set[str]:
    """Every name whose unit reaches a seed name, to a fixed point: through what it
    uses, or a fixture it asks for by argument name (fixtures: every fixture name;
    default, the fixtures defined in modules). poly: see polymorphic.

    A private name a module defines itself is reached there only from that module's
    own tainted definition (two modules' `_strings` are different functions).

    A plugin table (Unit.entries) is tainted here only when its own code outside the
    entries is, or (cautious) when a hit entry names no key of its own; an entry hit
    otherwise reaches the table's users through keyed_taint.

    dotted: each module's import path; a tainted module-level name NAME of module
    a.b also taints `a.b:NAME`, what a table entry `b.NAME` uses (see _qualify).
    seed_from: a private seed name -> the modules (import paths) whose own it is.

    closed: seed is a set the caller owns that _reach_direct already expanded; it is
    the taint set itself (grown in place and returned), not copied or expanded again.
    The cost then follows the modules given, not the size of the seed.

    helpers: indexes of the modules that are test files (see _unit_reach).
    askers: indexes of the modules where pytest fills arguments with fixtures (test
    files, conftests, modules that define a fixture); None is every module. A
    function elsewhere with a parameter named like a fixture (`desk`) does not ask
    for it (card 1518)."""
    tainted = cast(set, seed) if closed else _reach_direct(seed, cautious, attrs)
    modules = list(modules)
    fx = fixture_names(modules) if fixtures is None else fixtures
    owns = [_own(m, cautious) for m in modules]
    imported = [{} if cautious else _imported(m) for m in modules]
    # names a module binds by import, relative ones too: how another module's private
    # name can be this module's (card 1518)
    bound = [set() if cautious else {b for k, u in m.units.items() if k.startswith("import:") for b in u.binds}
             for m in modules]
    origin: dict[str, set[int]] = {  # a private name tainted by a module's own definition
        n: {i for i, d in enumerate(dotted) if d in set(mods)} for n, mods in seed_from.items()}
    units = _units(modules, poly, cautious, attrs, dotted, helpers)
    grew = True
    while grew:
        grew = False
        # a fixture, method or not, is asked for by name. Walk the fixtures, not the taint
        # set (large): a taint name has at most one leading dot, a fixture name none.
        asked = {f for f in fx if f in tainted or "." + f in tainted}
        for i, u, reach in units:
            if reach <= tainted and not any(i not in origin.get(r, ()) for r in reach & owns[i]):
                continue
            if u.entries:
                hit = bool(u.shell & tainted) or bool(u.requests & asked and _asks(i, askers)) or (
                    cautious and any(e & tainted and not k for e, k in u.entries))
            else:
                used = (u.uses if cautious else u.uses - u.weak) & tainted
                if imported[i]:
                    # `from a.b import n` takes a.b's n: not a namesake's elsewhere
                    used = {n for n in used if n not in imported[i]
                            or any(f"{p}:{o}" in tainted for p, o in imported[i][n])}
                if u.local and not cautious:  # `from a.b import n` in this code takes a.b's n
                    used = {n for n in used if n not in u.local
                            or any(f"{p}:{o}" in tainted for p, o in u.local[n])}
                if not cautious and u.module and u.key.startswith("import:"):
                    # `from a.b import n as k`: the unit binds k and uses n, a.b's n, so k is
                    # checked as a.b's n (card 1546: `import slugify as _slugify`)
                    used = {n for n in used
                            if (any(f"{p}:{o}" in tainted for p, o in imported[i][n]) if n in imported[i]
                                else f"{u.module}:{n}" in tainted)}
                # an import unit uses the names of the module it imports from (checked just
                # above), never a namesake this module defines: `from django.utils.text import
                # slugify as _slugify` beside this module's own `def slugify` (card 1546)
                if used & owns[i] and not u.key.startswith("import:"):  # namesakes tainted elsewhere are not this module's
                    used = {n for n in used if n not in owns[i] or i in origin.get(n, {i})}
                if not cautious:  # another module's private name, neither defined nor imported
                    # here (a nested `def _run` of this module's own): not that module's
                    used = {n for n in used if not (_private_class(n) and n in origin
                                                    and n not in owns[i] and n not in bound[i])}
                hit = bool(used or u.requests & asked and _asks(i, askers))
            if hit:
                for r in reach & owns[i]:
                    if i not in origin.setdefault(r, set()):
                        origin[r].add(i)
                        grew = True
                if not reach <= tainted:
                    tainted |= reach
                    grew = True
    return tainted


def keyed_taint(tainted: set[str], modules: Iterable[Module], fixtures: set[str],
                poly: frozenset[str] = frozenset(),
                dotted: Sequence[str | None] = (), cautious: bool = False,
                attrs: frozenset[str] = frozenset(),
                helpers: frozenset[int] = frozenset(),
                askers: frozenset[int] | None = None) -> dict[str, frozenset[str]]:
    """Names reached through a plugin table entry, each with the keys (strings only
    that entry names: its id, its suffixes) an input must name to pick the entry.
    A name already in tainted is not here."""
    keyed: dict[str, frozenset[str]] = {}
    modules = list(modules)
    owns = [_own(m, cautious) for m in modules]
    origin: dict[str, set[int]] = {}
    units = _units(modules, poly, cautious, attrs, dotted, helpers)
    grew = True
    while grew:
        grew = False
        asked = {t.lstrip("."): k for t, k in keyed.items()}
        for i, u, reach in units:
            if reach <= tainted:
                continue
            ks: set[str] = set()
            for e, k in u.entries:
                if (e if cautious else e - u.weak) & tainted:
                    ks.update(k)
            for n in u.uses & keyed.keys():
                if n not in owns[i] or i in origin.get(n, {i}):
                    ks |= keyed[n]
            for n in (u.requests & asked.keys() & fixtures) if _asks(i, askers) else ():
                ks |= asked[n]
            if not ks:
                continue
            for r in reach & owns[i]:
                origin.setdefault(r, set()).add(i)
            for r in reach - tainted:
                new = keyed.get(r, frozenset()) | ks
                if new != keyed.get(r):
                    keyed[r] = new
                    grew = True
    return keyed
