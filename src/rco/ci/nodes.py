"""Function-level test selection: the pytest node IDs a change can reach (card 1410).

`rco tests` first picks test files through the import graph (rco.ci.affected).
This module narrows each selected Python test file to its test functions:

1. Changed symbols. Each changed `.py` file is parsed at BASE and HEAD and
   cut into units: a function, a method, a class's own body, an import alias,
   a module-level assignment. A unit whose AST differs (or that exists on one
   side only) is changed, and the names it binds are the changed symbols.
   Line moves and comments change nothing. Module-level code that is none of
   these (a call, a loop, an `if` other than `if __name__ == "__main__"`) cannot be
   cut into names, so its file is opaque.
2. Reach. Every unit in the files the import graph selected names what it
   uses: names, attributes, argument names (fixtures), import aliases, and
   identifier-shaped strings (`monkeypatch.setattr(m, "fn")`). A unit that
   uses a tainted name taints the names it binds, until nothing changes. The
   match is by name, not by type, so it can select too much, never too little
   for code that names what it calls.
3. Tests. pytest's default collection: `test*` functions, `test*` methods of
   `Test*` classes (or of any class whose bases name `TestCase`). A test whose
   own uses (body, decorators, fixtures by argument name) hit a tainted name is
   selected as `path::test_fn` or `path::Class::test_fn`. A tainted non-test
   member of a test class (setup, a class attribute, a fixture method) selects
   the class as `path::Class`.

A file read by path (`ci/run.sh`, `tools/words.txt`, `docs/setup.md`) is a
changed symbol in each Python reader: the units whose text names it bind
changed names, so only the tests that reach those units run.

A test file falls back to the whole file when the name match cannot see the
change: it reaches through the import graph an opaque change (a changed
non-Python code file nobody reads by path, a changed conftest.py, a file that
does not parse, unresolvable module-level code) or a reader that names a
changed file in module-level code or is not Python (a name in a comment or
the module docstring is not a read); a changed or
tainted autouse fixture, `pytest_` hook or module `pytestmark` is in its scope
(its own file or an ancestor conftest.py; a plain fixture is matched by the
argument name that asks for it);
it imports by a computed name (`importlib`, `__import__`); it uses
`indirect=` parametrize; it is not Python. Test config and infra
(pyproject.toml, pytest.ini, a top-level conftest.py, ...) already make the
answer run-all upstream, and every test file is then listed whole.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

_IDENT = re.compile(r"[A-Za-z_]\w*")
_DYNAMIC = re.compile(rb"\bimport_module\b|\b__import__\b|\bimportlib\b|\brunpy\b")
_INDIRECT = re.compile(rb"\bindirect\s*=")


@dataclass(slots=True)
class Unit:
    """One cut of a module: the names it binds, what it uses, its AST for comparison."""
    key: str
    binds: frozenset[str]
    uses: set[str] = field(default_factory=set)
    dump: str = ""
    fixture: bool = False
    module: str | None = None  # an import: the module it names ("" when relative)
    requests: set[str] = field(default_factory=set)  # argument names: fixtures it may ask for
    provides: bool = False  # a pytest fixture (any @fixture), asked for by its name


@dataclass(slots=True)
class Module:
    units: dict[str, Unit]
    opaque: bool  # module-level code that is not a def, class, import or assignment


def _uses_in(node: ast.AST, outside: frozenset[str] = frozenset()) -> set[str]:
    """Names a unit uses. A name the unit itself assigns is local, not a use (a
    `global` or `nonlocal` one stays). outside: aliases of modules outside the repo
    (`pytest`, `json`); an attribute of one (`pytest.fixture`, `json.get`) is theirs."""
    out: set[str] = set()
    stores: set[str] = set()
    shared: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            (stores if isinstance(n.ctx, ast.Store) else out).add(n.id)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            shared.update(n.names)
        elif isinstance(n, ast.Attribute):
            if not (isinstance(n.value, ast.Name) and n.value.id in outside):
                out.add(n.attr)
        elif isinstance(n, ast.arg):
            stores.add(n.arg)  # a parameter is local; a fixture request is Unit.requests
        elif isinstance(n, ast.keyword) and n.arg:
            out.add(n.arg)
        elif isinstance(n, ast.alias):
            out.update(n.name.split("."))
            if n.asname:
                out.add(n.asname)
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.update(n.module.split("."))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and _IDENT.fullmatch(n.value):
            out.add(n.value)
    return (out - (stores - shared)) | (out & shared)


def _uses(node: ast.AST) -> set[str]:
    return _uses_in(node)


def _requests(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    a = fn.args
    return {x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)}


# hooks that only report: they cannot change what a test does
_REPORT_HOOKS = ("pytest_terminal_summary", "pytest_sessionfinish", "pytest_unconfigure",
                 "pytest_report_", "pytest_addoption", "pytest_warning_recorded")


def _is_fixture(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Code pytest runs for tests that do not name it: an autouse fixture or a pytest_ hook.

    A plain fixture is not: a test asks for it by argument name (or a usefixtures
    string), and that name is one of the test's uses.
    """
    if fn.name.startswith("pytest_"):
        return not fn.name.startswith(_REPORT_HOOKS)
    return any("fixture" in (u := _uses(d)) and "autouse" in u for d in fn.decorator_list)


def _main_guard(stmt: ast.stmt) -> bool:
    t = stmt.test if isinstance(stmt, ast.If) else None
    return (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == "__name__")


def _targets(stmt: ast.stmt) -> list[str] | None:
    """Names a module-level assignment binds, or None when it binds something else."""
    if isinstance(stmt, ast.Assign):
        tgts = stmt.targets
    elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        tgts = [stmt.target]
    else:
        return None
    names: list[str] = []
    for t in tgts:
        elts = t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]
        for e in elts:
            if not isinstance(e, ast.Name):
                return None
            names.append(e.id)
    return names


def _add(units: dict[str, Unit], key: str, binds: Iterable[str], node: ast.AST,
         fixture: bool = False, outside: frozenset[str] = frozenset()) -> None:
    u = units.get(key)
    if u is None:
        u = units[key] = Unit(key, frozenset(binds), fixture=fixture)
    u.uses |= _uses_in(node, outside)
    u.dump += ast.dump(node)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        u.requests |= _requests(node)
        u.provides = u.provides or any("fixture" in _uses(d) for d in node.decorator_list)
    u.fixture = u.fixture or fixture


def _outside(tree: ast.Module, roots: frozenset[str] | None) -> frozenset[str]:
    """Top-level import aliases of modules outside the repo (none when roots is None)."""
    if roots is None:
        return frozenset()
    out: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            out |= {a.asname or a.name.split(".")[0] for a in stmt.names
                    if a.name.split(".")[0] not in roots}
        elif isinstance(stmt, ast.ImportFrom) and not stmt.level and stmt.module \
                and stmt.module.split(".")[0] not in roots:
            out |= {a.asname or a.name for a in stmt.names}
    return frozenset(out)


def parse(text: bytes, roots: frozenset[str] | None = None) -> Module | None:
    """A module cut into units, or None when it does not parse. roots: see change."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out = _outside(tree, roots)
    units: dict[str, Unit] = {}
    opaque = False
    body = tree.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]  # the module docstring
    for stmt in body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _add(units, f"def:{stmt.name}", [stmt.name], stmt, _is_fixture(stmt), out)
        elif isinstance(stmt, ast.ClassDef):
            own = ast.ClassDef(stmt.name, stmt.bases, stmt.keywords, [], stmt.decorator_list,
                               getattr(stmt, "type_params", []))
            _add(units, f"class:{stmt.name}", [stmt.name], own, outside=out)
            for m in stmt.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    # a method binds its own name and, once tainted, its class
                    _add(units, f"def:{stmt.name}.{m.name}", [m.name, stmt.name], m, _is_fixture(m), out)
                else:
                    _add(units, f"class:{stmt.name}", [stmt.name], m, outside=out)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for a in stmt.names:
                bound = a.asname or a.name.split(".")[0]
                one = (ast.ImportFrom(stmt.module, [a], stmt.level) if isinstance(stmt, ast.ImportFrom)
                       else ast.Import([a]))
                _add(units, f"import:{bound}", [bound], one)
                units[f"import:{bound}"].module = (
                    "" if isinstance(stmt, ast.ImportFrom) and stmt.level else
                    (stmt.module if isinstance(stmt, ast.ImportFrom) else a.name) or "")
        elif (names := _targets(stmt)) is not None:
            _add(units, "assign:" + ",".join(names), names, stmt, outside=out)
        elif _main_guard(stmt) or isinstance(stmt, ast.Pass):
            continue  # a script entry point: tests import the module, they do not run it
        else:
            opaque = True
            _add(units, "module", [], stmt, outside=out)
    return Module(units, opaque)


@dataclass(frozen=True, slots=True)
class Change:
    names: frozenset[str]  # symbols bound by changed units
    fixtures: bool  # a changed unit is an autouse fixture or a pytest_ hook
    opaque: bool  # the change cannot be cut into names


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
    fixtures = False
    opaque = False
    for key in a.units.keys() | b.units.keys():
        ua, ub = a.units.get(key), b.units.get(key)
        if ua is not None and ub is not None and ua.dump == ub.dump:
            continue
        if key == "module":
            opaque = True
            continue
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
            names |= u.binds
            fixtures = fixtures or u.fixture
    return Change(frozenset(names), fixtures, opaque)


def fixture_names(modules: Iterable[Module]) -> set[str]:
    return {n for m in modules for u in m.units.values() if u.provides for n in u.binds}


def taint(seed: Iterable[str], modules: Iterable[Module], fixtures: set[str] | None = None) -> set[str]:
    """Every name whose unit reaches a seed name, to a fixed point: through what it
    uses, or a fixture it asks for by argument name (fixtures: every fixture name;
    default, the fixtures defined in modules)."""
    tainted = set(seed)
    modules = list(modules)
    fx = fixture_names(modules) if fixtures is None else fixtures
    units = [u for m in modules for u in m.units.values() if u.binds]
    grew = True
    while grew:
        grew = False
        for u in units:
            if not u.binds <= tainted and (u.uses & tainted or u.requests & tainted & fx):
                tainted |= u.binds
                grew = True
    return tainted


def _test_class(c: ast.ClassDef) -> bool:
    if c.name.startswith("Test"):
        return not any(isinstance(m, ast.FunctionDef) and m.name == "__init__" for m in c.body)
    return any("TestCase" in _uses(b) for b in c.bases)


def pick_tests(path: str, text: bytes, tainted: set[str], roots: frozenset[str] | None = None,
               fixtures: set[str] | None = None) -> tuple[list[str], str | None]:
    """(node IDs in one test file that use a tainted name, or a whole-file reason)."""
    if _DYNAMIC.search(text):
        return [path], "imports by a computed name"
    if _INDIRECT.search(text):
        return [path], "parametrize indirect="
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return [path], "does not parse"
    out_mods = _outside(tree, roots)
    own = parse(text, roots)
    fx = (fixtures or set()) | (fixture_names([own]) if own is not None else set())

    def _uses(node: ast.AST) -> set[str]:
        got = _uses_in(node, out_mods)
        for f in ast.walk(node):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                got |= _requests(f) & fx
        return got
    out: list[str] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name.startswith("test") and _uses(stmt) & tainted | ({stmt.name} & tainted):
                out.append(f"{path}::{stmt.name}")
        elif isinstance(stmt, ast.ClassDef) and _test_class(stmt):
            tests = [m for m in stmt.body
                     if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test")]
            rest = [m for m in stmt.body if m not in tests]
            own = ast.ClassDef(stmt.name, stmt.bases, stmt.keywords, rest, stmt.decorator_list,
                               getattr(stmt, "type_params", []))
            if _uses(own) & tainted or {m.name for m in rest if hasattr(m, "name")} & tainted:
                out.append(f"{path}::{stmt.name}")
                continue
            out += [f"{path}::{stmt.name}::{m.name}" for m in tests
                    if _uses(m) & tainted or m.name in tainted]
    return out, None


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


def select_nodes(changed: Sequence[str], tests: Sequence[str], files: Sequence[str],
                 base_src: Mapping[str, bytes], head_src: Mapping[str, bytes],
                 rev: Mapping[str, set[str]],
                 by_path: Mapping[str, Sequence[str]] = {}) -> Nodes:
    """Narrow the selected test files to node IDs; pure, for tests.

    files: changed files plus everything that imports them (the file-level reach).
    rev: imported path -> paths that import it, at BASE and HEAD.
    """
    py = [p for p in changed if p.endswith(".py")]
    opaque: set[str] = {p for p in changed if not p.endswith(".py")}
    conf_dirs: list[str] = []  # a changed conftest.py whose change has no names: its whole directory
    names: set[str] = set()
    local: dict[str, set[str]] = {}  # a changed test file's names: no other file imports a test
    fixture_files: set[str] = set()
    roots = frozenset(_root(q) for src in (base_src, head_src) for q in src if q.endswith(".py"))
    tests_set = set(tests)
    for p in py:
        c = change(base_src.get(p), head_src.get(p), roots)
        if p in tests_set and p in head_src and (m := parse(head_src[p])) is not None:
            local[p] = taint(c.names, [parse(head_src[p], roots) or m])
        else:
            names |= c.names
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
            m = parse(head_src[r], roots) if r.endswith(".py") and r in head_src else None
            if m is None:
                readers.add(r)
                continue
            # named only in a comment or the module docstring: nothing runs that text
            hits = [u for u in m.units.values() if name in u.dump]
            if any(not u.binds for u in hits):
                readers.add(r)
            for u in hits:
                names |= u.binds
                fixture_files |= {r} if u.fixture else set()
    read = opaque & set(by_path)  # its importers still see it (a sourced script)
    start = (opaque - read) | readers | {i for p in read for i in rev.get(p, ())}
    blind = _closure(start, rev)
    modules = [m for p in files if p.endswith(".py") and p in head_src
               and (m := parse(head_src[p], roots)) is not None]
    confs = {c: parse(head_src[c], roots) for t in tests for c in _ancestor_conftests(t)
             if c in head_src}
    fx = fixture_names([*modules, *(m for m in confs.values() if m is not None)])
    for p in local:
        m = parse(head_src[p], roots)
        local[p] = taint(local[p], [m], fx | fixture_names([m])) if m is not None else local[p]
    tainted = taint(names, [*modules, *(m for m in confs.values() if m is not None)], fx)
    out: list[str] = []
    whole: list[tuple[str, str]] = []
    conftest_mods: dict[str, Module | None] = {}
    for t in tests:
        reason = None
        if not t.endswith(".py") or t not in head_src:
            reason = "not a Python test file"
        elif t in blind:
            reason = "reaches a change the name match cannot see"
        elif any(t.startswith(d) for d in conf_dirs):
            reason = "a conftest.py over it changed in module-level code"
        elif t in fixture_files:
            reason = "an autouse fixture or pytest hook changed"
        else:
            for c in _ancestor_conftests(t) + [t]:
                if c != t and c not in head_src:
                    continue
                m = conftest_mods.setdefault(c, parse(head_src[c], roots))
                # the unit's own reach, not its name: every conftest has a pytest_configure
                if m is not None and any((u.fixture or "pytestmark" in u.binds)
                                         and (u.uses & tainted or u.requests & tainted & fx)
                                         for u in m.units.values()):
                    reason = f"autouse fixture, hook or pytestmark in {c} reaches a change"
                    break
        if reason is None:
            picked, reason = pick_tests(t, head_src[t], tainted | local.get(t, set()), roots, fx)
            if reason is None:
                out += picked
                continue
        out.append(t)
        whole.append((t, reason))
    return Nodes(tuple(sorted(set(out))), tuple(whole))
