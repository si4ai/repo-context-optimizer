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
   for code that names what it calls. A method is matched only as an attribute
   (`x.run`, not a bare `run`), and it taints its class only when something
   that does not name it runs it: a dunder, or a base from outside the repo
   (`argparse`, `ast`). An import uses the names it takes, not its module path.
   A dropped in-repo import reaches past its file only through an importer
   that takes the name from it. A deleted or renamed test file seeds nothing:
   no code imports a test.
3. Tests. pytest's default collection: `test*` functions, `test*` methods of
   `Test*` classes (or of any class whose bases name `TestCase`). A test whose
   own uses (body, decorators, fixtures by argument name) hit a tainted name is
   selected as `path::test_fn` or `path::Class::test_fn`. A tainted non-test
   member of a test class (setup, a class attribute, a fixture method) selects
   the class as `path::Class`.

A file read by path (`ci/run.sh`, `tools/words.txt`, `docs/setup.md`) is a
changed symbol in each Python reader: the units whose text names it bind
changed names, so only the tests that reach those units run. So is a file
in a directory a unit walks or globs (`SRC.rglob("*.py")`, see tree_scans):
the units that walk it are changed.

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
import fnmatch
import functools
import hashlib
import posixpath
import re
import sys
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Mapping, Sequence, cast

from rco.core import textio
from rco.core.reader import BaseReader
from rco.ci.go_nodes import is_go_test, pick_go_tests, tainted_from as go_tainted
from rco.ci.java_nodes import is_java_test, pick_java_tests, tainted_from as java_tainted
from rco.ci.js_nodes import is_js_test, pick_js_tests, tainted_from as js_tainted
from rco.ci.rust_nodes import is_rust_file, is_rust_test, pick_rust_tests, tainted_from as rust_tainted

_LANG_TESTS = (
    (is_go_test, pick_go_tests),
    (is_js_test, pick_js_tests),
    (is_java_test, pick_java_tests),
    (is_rust_test, pick_rust_tests),
)

_IDENT = re.compile(r"[A-Za-z_]\w*")
_DYNAMIC = re.compile(rb"\bimport_module\b|\b__import__\b|\bimportlib\b|\brunpy\b")
_INDIRECT = re.compile(rb"\bindirect\s*=")
_SCAN_HINT = re.compile(rb"\b(?:rglob|glob|iglob|iterdir|walk|listdir|scandir)\s*\(")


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
    strs: list[str] = field(default_factory=list)  # string constants it runs (no docstrings)
    # a plugin table (see _entries): what each entry uses and the keys only it names,
    # and what the assignment uses outside its entries
    entries: list[tuple[frozenset[str], tuple[str, ...]]] = field(default_factory=list)
    shell: set[str] = field(default_factory=set)
    # names in uses that only an identifier-shaped string gives (`"index"`), not code
    # and not the name argument of getattr, setattr or patch: the direct set skips them
    weak: set[str] = field(default_factory=set)
    # attributes the unit defines: a class's fields (`source: str`), `self.x = ...`
    attrs: set[str] = field(default_factory=set)
    # `from a.b import n as k` inside the unit's own code: k -> (a.b, n), what a use of k
    # there takes (the module-level imports are units of their own)
    local: dict[str, list[tuple[str, str]]] = field(default_factory=dict)


@dataclass(slots=True)
class Module:
    units: dict[str, Unit]
    opaque: bool  # module-level code that is not a def, class, import or assignment


# calls whose string argument names code: getattr(x, "run"), patch("mod.f"), setattr
_NAMING_CALLS = frozenset({"getattr", "hasattr", "setattr", "delattr", "patch", "setitem",
                           "import_module", "__import__", "attrgetter", "methodcaller"})


def _chain(n: ast.AST) -> list[str] | None:
    """`a.b.c` as ["a", "b", "c"]; None for anything else."""
    parts: list[str] = []
    while isinstance(n, ast.Attribute):
        parts.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name):
        return [n.id, *reversed(parts)]
    return None


def _uses_in(node: ast.AST, outside: frozenset[str] = frozenset(),
             aliases: Mapping[str, str] = {}, weak: set[str] | None = None,
             nodes: Sequence[ast.AST] | None = None) -> set[str]:
    """Names a unit uses. A name the unit itself assigns is local, not a use (a
    `global` or `nonlocal` one stays). outside: aliases of modules outside the repo
    (`pytest`, `json`); an attribute of one (`pytest.fixture`, `json.get`) is theirs.

    aliases: a name an import binds -> the dotted path it imports. `mod.f` with mod an
    alias is also the use `a.b.mod:f`, which only that module's own `f` answers (a
    module function named like a builtin method, `index`, is reached no other way).

    weak, when given, gets the names only an identifier-shaped string gave.

    nodes: list(ast.walk(node)), when the caller has it already (a unit is walked once,
    not once per question asked of it).

    A bare name is `name`; an attribute is `.name`. A method is reached only as an
    attribute (`self.run`, `cmd.run`): a bare `run` is the module's own (a helper, an
    import), never a method. A string or a keyword may be either, so it is both."""
    if nodes is None:
        nodes = list(ast.walk(node))
    out: set[str] = set()
    stores: set[str] = set()
    shared: set[str] = set()
    # a keyword to a function outside the repo (`pytest.fixture(scope=...)`) names its
    # parameter, not a repo name
    theirs = {id(k) for n in nodes if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
              and n.func.value.id in outside for k in n.keywords}
    named = {id(a) for n in nodes if isinstance(n, ast.Call)
             and (_chain(n.func) or [""])[-1] in _NAMING_CALLS for a in n.args}
    from_strings: set[str] = set()
    local = dict(aliases)  # plus the imports inside the unit
    for n in nodes:
        if isinstance(n, ast.Import):
            for a in n.names:
                local[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for a in n.names:
                local[a.asname or a.name] = f"{n.module}.{a.name}"
        elif isinstance(n, ast.ImportFrom):  # relative: the module path is not known here
            for a in n.names:
                local[a.asname or a.name] = "?"
    for n in nodes:
        if isinstance(n, ast.Name):
            (stores if isinstance(n.ctx, ast.Store) else out).add(n.id)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            shared.update(n.names)
        elif isinstance(n, ast.Attribute):
            if not (isinstance(n.value, ast.Name) and n.value.id in outside):
                out.add("." + n.attr)
                chain = _chain(n.value) if local else None
                if chain and local.get(chain[0]) == "?":
                    out.add("?" + n.attr)  # an attribute of a module imported by a relative path
                elif chain and chain[0] in local:
                    out.add(f"{'.'.join([local[chain[0]], *chain[1:]])}:{n.attr}")
        elif isinstance(n, ast.arg):
            stores.add(n.arg)  # a parameter is local; a fixture request is Unit.requests
        elif isinstance(n, ast.keyword) and n.arg and id(n) not in theirs:
            out |= {n.arg, "." + n.arg}
            from_strings |= {n.arg, "." + n.arg}  # a parameter name, not a call of a module's name
        elif isinstance(n, ast.ImportFrom):
            # the names it takes from the module, not the module path: `from rco.core
            # import redact` uses `redact`; a name that happens to be `rco` or `core`
            # elsewhere is not what it imports. `import a.b` binds a module, and a
            # change inside it reaches its users through the attributes they name.
            out.update(a.name for a in n.names if a.name != "*")
            out.update(a.asname for a in n.names if a.asname)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and _IDENT.fullmatch(n.value):
            out |= {n.value, "." + n.value}
            if id(n) not in named:
                from_strings |= {n.value, "." + n.value}
    got = (out - (stores - shared)) | (out & shared)
    if weak is not None:
        # a name code also uses is strong; so is one a getattr-style call names
        strong = got - from_strings
        for n in nodes:
            if isinstance(n, ast.Name):
                strong.add(n.id)
            elif isinstance(n, ast.Attribute):
                strong.add("." + n.attr)
        weak |= from_strings & got - strong
    return got


def _uses(node: ast.AST) -> set[str]:
    """Every name node uses, bare or as an attribute (`pytest.fixture` is `fixture`)."""
    return {n.lstrip(".") for n in _uses_in(node)}


def _reach(binds: Iterable[str]) -> set[str]:
    """The uses that reach what binds bind: a module-level `f` is reached as `f` and
    as `mod.f`; a method `.m` only as an attribute."""
    return {u for b in binds for u in ((b,) if b.startswith(".") else (b, "." + b))}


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


_WRAPPERS = frozenset({"tuple", "list", "set", "frozenset", "sorted", "dict"})


def _entries(stmt: ast.stmt, outside: frozenset[str],
             aliases: Mapping[str, str] = {}) -> tuple[list, set[str]] | None:
    """A plugin table: a module-level tuple, list, set or dict (also wrapped in tuple(),
    sorted() and the like) of two or more entries that each name a different
    in-repo thing (`(Spec(name="go", extractor=GoExtractor()), Spec(name="rust", ...))`).

    A table that imports every plugin does not make each plugin reach the others:
    a change to one entry reaches the table's users only for the inputs that pick
    that entry, which the entry's own keys name (rco.ci.nodes.select_nodes): its
    strings, and the parts of the module paths its names import that no other entry's
    do (`_kotlin_lex.LEXER`, imported from rco.lang.kotlin, has the key `kotlin`). Returns
    ([(entry uses, keys only that entry names)], uses outside the entries), or None.
    """
    v = getattr(stmt, "value", None)
    while True:
        if isinstance(v, ast.Call) and getattr(v.func, "id", "") in _WRAPPERS and v.args:
            v = v.args[0]
        elif isinstance(v, (ast.DictComp, ast.ListComp, ast.SetComp, ast.GeneratorExp)) \
                and len(v.generators) == 1:
            v = v.generators[0].iter  # {lx.name: lx for lx in (A.LEXER, B.LEXER)}
        else:
            break
    if isinstance(v, (ast.Tuple, ast.List, ast.Set)):
        elts = list(v.elts)
    elif isinstance(v, ast.Dict):
        elts = [x for x in v.values if x is not None]
    else:
        return None
    if len(elts) < 2 or not all(isinstance(e, (ast.Call, ast.Name, ast.Attribute)) for e in elts):
        return None
    uses = [frozenset(_qualify(e, _uses_in(e, outside), aliases)) for e in elts]
    common = frozenset.intersection(*uses)
    if len({u - common for u in uses}) < len(uses) or not all(u - common for u in uses):
        return None  # entries that do not each name something of their own: no plugins
    strs = [tuple(dict.fromkeys(n.value for n in ast.walk(e)
                                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value))
            for e in elts]
    strs = [(*ks, *dict.fromkeys(part for n in u if aliases.get(n, "?") != "?" for part in _path_keys(aliases[n])))
            for ks, u in zip(strs, uses)]
    seen: dict[str, int] = {}
    for ks in strs:
        for k in ks:
            seen[k] = seen.get(k, 0) + 1
    entries = [(u, tuple(k for k in ks if seen[k] == 1)) for u, ks in zip(uses, strs)]
    ids = {id(e) for e in elts}

    class _Hollow(ast.NodeTransformer):
        def generic_visit(self, node):
            if id(node) in ids:
                return ast.Constant(None)
            return super().generic_visit(node)
    import copy
    hollow = copy.deepcopy(stmt)
    ids = {id(x) for x in _same_nodes(stmt, hollow, ids)}
    shell = _uses_in(_Hollow().visit(hollow), outside)
    return entries, shell


def _path_keys(path: str) -> list[str]:
    """The parts of an import path that name a plugin: `rco.lang.docker.parse.NAMES`
    names docker and NAMES, not the file `parse` (a file name a test names in prose
    by accident). Of four parts the last is dropped; of five or more the one before
    the last."""
    parts = path.split(".")
    if len(parts) >= 5:
        return [*parts[:-2], parts[-1]]
    return parts[:-1] if len(parts) == 4 else parts


def _qualify(e: ast.AST, uses: set[str], aliases: Mapping[str, str]) -> set[str]:
    """An entry's uses with `mod.NAME`, mod an import, as `path.of.mod:NAME`: every
    entry of `(_go_lex.LEXER, _kotlin_lex.LEXER)` names `.LEXER`, but each a different
    module's (taint adds `module:NAME` for what a module defines)."""
    quals = {(n.attr, f"{aliases[n.value.id]}:{n.attr}") for n in ast.walk(e)
             if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in aliases}
    plain = {n.attr for n in ast.walk(e) if isinstance(n, ast.Attribute)
             and not (isinstance(n.value, ast.Name) and n.value.id in aliases)}
    out = set(uses)
    for attr, q in quals:
        out.add("?" + attr if q.startswith("?:") else q)
        if attr not in plain:
            out.discard("." + attr)
    return out


def _same_nodes(a: ast.AST, b: ast.AST, ids: set[int]) -> list[ast.AST]:
    """The nodes of b at the places of a's nodes whose id is in ids (b a deep copy of a)."""
    out = []
    for x, y in zip(ast.walk(a), ast.walk(b)):
        if id(x) in ids:
            out.append(y)
    return out


def _add(units: dict[str, Unit], key: str, binds: Iterable[str], node: ast.AST,
         fixture: bool = False, outside: frozenset[str] = frozenset(),
         aliases: Mapping[str, str] = {}) -> None:
    u = units.get(key)
    if u is None:
        u = units[key] = Unit(key, frozenset(binds), fixture=fixture)
    nodes = list(ast.walk(node))
    u.uses |= _uses_in(node, outside, aliases, u.weak, nodes)
    u.attrs |= {"." + n.attr for n in nodes
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    if key.startswith("class:"):
        for st in (node.body if isinstance(node, ast.ClassDef) else [node]):
            for t in (st.targets if isinstance(st, ast.Assign) else [st.target] if isinstance(st, ast.AnnAssign) else []):
                if isinstance(t, ast.Name):
                    u.attrs.add("." + t.id)
    u.dump += ast.dump(node)
    u.strs += _strings(node, nodes)
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level and not key.startswith("import:"):
            for a in n.names:
                u.local.setdefault(a.asname or a.name, []).append((n.module, a.name))
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        u.requests |= _requests(node)
        u.provides = u.provides or any("fixture" in _uses(d) for d in node.decorator_list)
    u.fixture = u.fixture or fixture


def _docstrings(node: ast.AST, nodes: Sequence[ast.AST] | None = None) -> set[int]:
    """ids of the bare string statements under node (docstrings): prose, not text code runs."""
    return {id(n.value) for n in (ast.walk(node) if nodes is None else nodes)
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


class _NoProse(ast.NodeTransformer):
    """Drops docstrings; with written=True also the file names a file writes, not reads:
    dict keys (`{"README.md": "# x"}`, a fixture tree) and names joined onto a
    parameter (`tmp_path / "README.md"`)."""

    def __init__(self, written: bool = False) -> None:
        self.written = written
        self.params: list[set[str]] = []

    def visit_Expr(self, node: ast.Expr) -> ast.AST:
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return ast.Pass()
        return self.generic_visit(node)

    def _fn(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> ast.AST:
        self.params.append(set().union(*self.params[-1:], _requests(node) if not isinstance(node, ast.Lambda)
                                       else {a.arg for a in node.args.args}))
        try:
            return self.generic_visit(node)
        finally:
            self.params.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = _fn

    def visit_Dict(self, node: ast.Dict) -> ast.AST:
        if self.written:
            node.keys = [ast.Constant("") if isinstance(k, ast.Constant) and isinstance(k.value, str) else k
                         for k in node.keys]
        return self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        if (self.written and isinstance(node.op, ast.Div) and isinstance(node.right, ast.Constant)
                and self._param(node.left)):
            node.right = ast.Constant("")
        return self.generic_visit(node)

    def _param(self, e: ast.AST) -> bool:
        while isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
            e = e.left
        return isinstance(e, ast.Name) and bool(self.params) and e.id in self.params[-1]


def code_text(text: bytes, written: bool = False) -> bytes | None:
    """Python source without comments and docstrings (what runs), or None when it does
    not parse. written: also drop the file names it only writes (see _NoProse)."""
    try:
        return textio.key_bytes(ast.unparse(_NoProse(written).visit(ast.parse(text))))
    except (SyntaxError, ValueError, RecursionError):
        return None


def _strings(node: ast.AST, nodes: Sequence[ast.AST] | None = None) -> list[str]:
    if nodes is None:
        nodes = list(ast.walk(node))
    skip = _docstrings(node, nodes)
    return [n.value for n in nodes
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


def _module_aliases(tree: ast.Module) -> dict[str, str]:
    """A name a top-level import binds -> the dotted path it imports (`?` when relative)."""
    out: dict[str, str] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for a in stmt.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(stmt, ast.ImportFrom):
            for a in stmt.names:
                out[a.asname or a.name] = f"{stmt.module}.{a.name}" if stmt.module and not stmt.level else "?"
    return out


def _statements(tree: ast.AST) -> Iterator[ast.AST]:
    """The statements of tree at any depth (and the except and match clauses that hold
    some). A statement lies in no expression, so this is ast.walk's statements without
    visiting every expression node."""
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(c for c in ast.iter_child_nodes(node)
                     if isinstance(c, (ast.stmt, ast.excepthandler, ast.match_case)))


def _outside(tree: ast.Module, roots: frozenset[str] | None) -> frozenset[str]:
    """Import aliases of modules outside the repo, in a function too (none when roots is None)."""
    if roots is None:
        return frozenset()
    out: set[str] = set()
    for stmt in _statements(tree):  # an import inside a function too
        if isinstance(stmt, ast.Import):
            out |= {a.asname or a.name.split(".")[0] for a in stmt.names
                    if a.name.split(".")[0] not in roots}
        elif isinstance(stmt, ast.ImportFrom) and not stmt.level and stmt.module \
                and stmt.module.split(".")[0] not in roots:
            out |= {a.asname or a.name for a in stmt.names}
    return frozenset(out)


# Bases that call no method of a subclass by a name the subclass's users never write.
_STRUCTURAL = frozenset({"typing", "typing_extensions", "abc", "enum", "dataclasses", "collections.abc"})


def _implicit(name: str) -> bool:
    """A dunder or sunder method: Python or a base runs it (`Box()` runs `__init__`,
    `Enum` runs `_missing_`) where the caller names only the class."""
    return len(name) > 2 and name.startswith("_") and name.endswith("_")


def _hosted(cls: ast.ClassDef, tree: ast.Module, roots: frozenset[str] | None) -> bool:
    """Whether a base from outside the repo may call the class's methods by convention
    (`ast.NodeTransformer` runs `visit_Expr`, `argparse.ArgumentParser` runs `error`).
    A base imported from typing, abc, enum or dataclasses is structural; a builtin
    (`object`, `Exception`) or an in-repo base runs no method of its own accord.
    roots None treats every imported base as a host."""
    imported: dict[str, str] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            imported |= {a.asname or a.name.split(".")[0]: a.name for a in stmt.names}
        elif isinstance(stmt, ast.ImportFrom) and not stmt.level and stmt.module:
            imported |= {a.asname or a.name: stmt.module for a in stmt.names}
    for b in (*cls.bases, *(k.value for k in cls.keywords)):
        while isinstance(b, (ast.Attribute, ast.Subscript, ast.Call)):
            b = b.value if not isinstance(b, ast.Call) else b.func
        mod = imported.get(b.id) if isinstance(b, ast.Name) else None
        if mod is None or mod in _STRUCTURAL:
            continue
        if roots is None or mod.split(".")[0] not in roots:
            return True
    return False


# Bump when `_parse` or the Unit shape changes what a cached module holds.
_PARSE_VERSION = "16"


class ParseReader(BaseReader):
    """The view of a Python file that is its cut into units: the JSON form of parse(text, roots)."""

    name = "py_parse_blob"

    def parts(self, sources, path, roots=None):
        return _blob_parse_parts(sources, path, roots)

    def build(self, path, data, roots=None):
        return _parse_obj(data, roots)


def _unit_obj(u: Unit) -> dict:
    return {"key": u.key, "binds": sorted(u.binds), "uses": sorted(u.uses), "dump": u.dump,
            "fixture": u.fixture, "module": u.module, "requests": sorted(u.requests),
            "provides": u.provides, "strs": u.strs,
            "entries": [[sorted(e), list(k)] for e, k in u.entries], "shell": sorted(u.shell),
            "weak": sorted(u.weak), "attrs": sorted(u.attrs),
            "local": {k: [list(t) for t in v] for k, v in sorted(u.local.items())}}


def _unit_from(o: dict) -> Unit:
    return Unit(o["key"], frozenset(o["binds"]), set(o["uses"]), o["dump"], o["fixture"], o["module"],
                set(o["requests"]), o["provides"], list(o["strs"]),
                [(frozenset(e), tuple(k)) for e, k in o.get("entries", [])], set(o.get("shell", [])),
                set(o.get("weak", [])), set(o.get("attrs", [])),
                {k: [tuple(t) for t in v] for k, v in o.get("local", {}).items()})


def _parse_obj(text: bytes, roots: frozenset[str] | None) -> dict:
    """The JSON form of parse(): units in order, or {"units": None} for a file that does not parse."""
    m = _parse(text, roots)
    if m is None:
        return {"units": None}
    return {"units": [_unit_obj(u) for u in m.units.values()], "opaque": m.opaque}


def _parse_from(o: dict) -> Module | None:
    if o["units"] is None:
        return None
    return Module({u["key"]: _unit_from(u) for u in o["units"]}, o["opaque"])


def parse(text: bytes, roots: frozenset[str] | None = None) -> Module | None:
    """A module cut into units, or None when it does not parse. roots: see change.

    Kept in memo.scope() by text and roots, and in the facts store (card 1373) by the
    digest of both: the same file is cut once per run, and once per machine while its
    bytes and the repo's top-level names stay put. The callers only read the result."""
    from rco.core import memo
    return memo.cached("py_parse", (text, roots), lambda: _parse_cached(text, roots))


def _parse_cached(text: bytes, roots: frozenset[str] | None) -> Module | None:
    from rco.store.facts import active as facts_active, cached_layer, layer_key
    if facts_active() is None:
        return _parse(text, roots)
    import sys
    key = layer_key("py_parse", _PARSE_VERSION, list(sys.version_info[:2]),
                    hashlib.sha256(text).hexdigest(),
                    None if roots is None else sorted(roots))
    return _parse_from(cached_layer("py_parse", key, lambda: _parse_obj(text, roots)))


def _blob_parse_parts(src, p: str, roots: frozenset[str] | None) -> list:
    import sys
    return [src.blob(p), _PARSE_VERSION, list(sys.version_info[:2]), None if roots is None else sorted(roots)]


def parse_in(src: Mapping[str, bytes], p: str, roots: frozenset[str] | None = None) -> Module | None:
    """parse(src[p], roots), kept by p's blob id when src is a Sources (card 1592): a file
    whose cut the facts store holds is not read."""
    from rco.core.sources import Sources
    if not isinstance(src, Sources):
        return parse(src[p], roots)
    from rco.core import memo
    parts = _blob_parse_parts(src, p, roots)
    return memo.cached("py_parse_blob", (parts[0], roots), lambda: _parse_from(
        src.reader.like(ParseReader).get(src, [p], roots=roots)[p]))


def prefetch_parse(src: Mapping[str, bytes], paths: Iterable[str], roots: frozenset[str] | None = None) -> None:
    """Read, in one git call, the files of paths whose cut the facts store lacks."""
    from rco.core.sources import Sources
    if isinstance(src, Sources):
        reader = src.reader.like(ParseReader)
        want = [p for p in paths if p in src]
        # one batch get for every path, not one stored() per path (card 1601)
        src.fetch(reader.missing(reader.name, {p: reader.parts(src, p, roots=roots) for p in want}))


def _parse(text: bytes, roots: frozenset[str] | None = None) -> Module | None:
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
    aliases: dict[str, str] = {}  # a name an import binds -> the dotted path it imports
    for stmt in body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _add(units, f"def:{stmt.name}", [stmt.name], stmt, _is_fixture(stmt), out, aliases)
        elif isinstance(stmt, ast.ClassDef):
            own = ast.ClassDef(stmt.name, stmt.bases, stmt.keywords, [], stmt.decorator_list,
                               getattr(stmt, "type_params", []))
            _add(units, f"class:{stmt.name}", [stmt.name], own, outside=out, aliases=aliases)
            hosted = _hosted(stmt, tree, roots)
            for m in stmt.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    # a method binds its own name; its callers name it. It binds its class
                    # too only when code that does not name it calls it (see _implicit)
                    binds = ["." + m.name, *([stmt.name] if hosted or _implicit(m.name) else [])]
                    _add(units, f"def:{stmt.name}.{m.name}", binds, m, _is_fixture(m), out, aliases)
                else:
                    _add(units, f"class:{stmt.name}", [stmt.name], m, outside=out, aliases=aliases)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for a in stmt.names:
                bound = a.asname or a.name.split(".")[0]
                one = (ast.ImportFrom(stmt.module, [a], stmt.level) if isinstance(stmt, ast.ImportFrom)
                       else ast.Import([a]))
                _add(units, f"import:{bound}", [bound], one)
                if isinstance(stmt, ast.Import):
                    aliases[bound] = a.name if a.asname else bound
                elif stmt.module and not stmt.level:
                    aliases[bound] = f"{stmt.module}.{a.name}"
                else:
                    aliases[bound] = "?"
                units[f"import:{bound}"].module = (
                    "" if isinstance(stmt, ast.ImportFrom) and stmt.level else
                    (stmt.module if isinstance(stmt, ast.ImportFrom) else a.name) or "")
        elif (names := _targets(stmt)) is not None:
            _add(units, "assign:" + ",".join(names), names, stmt, outside=out, aliases=aliases)
            table = _entries(stmt, out, aliases)
            if table is not None:
                units["assign:" + ",".join(names)].entries, units["assign:" + ",".join(names)].shell = table
        elif _main_guard(stmt) or isinstance(stmt, ast.Pass):
            continue  # a script entry point: tests import the module, they do not run it
        else:
            opaque = True
            _add(units, "module", [], stmt, outside=out, aliases=aliases)
    for u in units.values():  # only compared for equality: keep the digest, not the dump
        u.dump = hashlib.sha256(textio.key_bytes(u.dump)).hexdigest()
    return Module(units, opaque)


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


_PATHISH = re.compile(r"[\w.-]+(?:/[\w.-]+)*")
_FIXTURE_DIRS = frozenset({"testdata", "test_data", "fixtures", "__tests__", "golden"})


def _import_path(path: str, roots: frozenset[str] | None) -> str | None:
    """A Python file's import path (src/rco/lang/kotlin/lex.py: rco.lang.kotlin.lex),
    from its first part that is a root package; None outside them."""
    parts = path.removesuffix(".py").split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    for i, x in enumerate(parts):
        if roots is not None and x in roots:
            return ".".join(parts[i:])
    return None


def _names_file(text: str, path: str) -> bool:
    """Whether a string is a path to path: the whole path, its name, or a path ending
    in it (`root / "docs/BUILD.md"` or `"dev/BUILD.md"`)."""
    t = text.strip().strip("/")
    return bool(_PATHISH.fullmatch(t)) and (path == t or path.endswith("/" + t))


def _code_uses(u: Unit) -> set[str]:
    """What a unit uses by name in its code: its uses without the identifier-shaped
    strings it passes (`mktemp("facts")` names a directory, not the facts function)."""
    strs = {x for x in u.strs if _IDENT.fullmatch(x)}
    return u.uses - strs - {"." + x for x in strs}


@functools.lru_cache(maxsize=None)
def _key_rx(k: str) -> re.Pattern[str]:
    pre = "" if k.startswith(".") else r"(?<![\w])"
    return re.compile(pre + re.escape(k) + r"(?![\w])")


_WORD = re.compile(r"\w+")


def key_hits(keys: Iterable[str], text: str, words: frozenset[str] | None = None) -> bool:
    """Whether text names one of keys: a suffix key (`.kt`) after anything, any other
    key as a whole token (`kotlin`, not `kotlinx`).

    words: the `\\w+` runs of text, when the caller has them. A key made of word
    characters only is a whole token exactly when it is one of those runs, so it costs
    a set lookup, not a scan of text (card 1480)."""
    for k in keys:
        if k.isidentifier() and k.isascii():
            if words is None:
                words = frozenset(_WORD.findall(text))
            if k in words:
                return True
        elif k and _bounded(k, text) or not k and _key_rx(k).search(text):
            return True
    return False


def _bounded(k: str, text: str) -> bool:
    """re.search(_key_rx(k), text) for a non-empty k, by str.find (a lookbehind pattern
    has no literal prefix to skip ahead on, so the regex tries every position)."""
    n, size, i = len(k), len(text), text.find(k)
    while i >= 0:
        j = i + n
        if (k[0] == "." or i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")) \
                and (j == size or not (text[j].isalnum() or text[j] == "_")):
            return True
        i = text.find(k, i + 1)
    return False


def _test_class(c: ast.ClassDef) -> bool:
    if c.name.startswith("Test"):
        return not any(isinstance(m, ast.FunctionDef) and m.name == "__init__" for m in c.body)
    # `"TestCase" in _uses(b)` is set membership, so only a base named exactly TestCase
    # counted: Django's `class SlugifyTests(SimpleTestCase)` was no test class and its
    # tests could never be picked (card 1546). A base whose name holds Test or Case
    # (SimpleTestCase, WidgetTest, OperationTestBase) is a test base too.
    return any("Test" in n or n.endswith("Case") for b in c.bases for n in _uses(b))


def _name_sets(node: ast.AST, out_mods, aliases) -> list[list[str]]:
    """[uses, weak uses, parameter names] of a node: what pick_from_facts needs of it, in JSON form."""
    weak: set[str] = set()
    got = _uses_in(node, out_mods, aliases, weak)
    asked: set[str] = set()
    for f in ast.walk(node):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            asked |= _requests(f)
    return [sorted(got), sorted(weak), sorted(asked)]


def file_facts(text: bytes, roots: frozenset[str] | None = None) -> dict:
    """What pick_from_facts needs of one Python test file, as JSON and apart from the change.

    The file's whole-file flags, the fixtures it defines, and per test function and test
    class the names it uses, the names it would not use outside --cautious, and its
    parameters. Which node a change picks is answered from this (pick_from_facts): the
    tainted set, the repo's fixtures and --cautious are applied at lookup, so one file's
    facts are kept by its blob id (card 1592)."""
    out: dict = {"dynamic": bool(_DYNAMIC.search(text)), "indirect": bool(_INDIRECT.search(text)),
                 "parses": True, "fixtures": [], "items": []}
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        out["parses"] = False
        return out
    out_mods = _outside(tree, roots)
    aliases = _module_aliases(tree)
    own = parse(text, roots)
    out["fixtures"] = sorted(fixture_names([own])) if own is not None else []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name.startswith("test"):
                out["items"].append(["def", stmt.name, _name_sets(stmt, out_mods, aliases)])
        elif isinstance(stmt, ast.ClassDef) and _test_class(stmt):
            tests = [m for m in stmt.body
                     if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test")]
            rest = [m for m in stmt.body if m not in tests]
            own_cls = ast.ClassDef(stmt.name, stmt.bases, stmt.keywords, rest, stmt.decorator_list,
                                   getattr(stmt, "type_params", []))
            out["items"].append(["class", stmt.name, _name_sets(own_cls, out_mods, aliases),
                                 sorted("." + m.name for m in rest if hasattr(m, "name")),
                                 [[m.name, _name_sets(m, out_mods, aliases)] for m in tests]])
    return out


def pick_from_facts(path: str, facts: dict, tainted: set[str], fixtures: set[str] | None = None,
                    classes: Iterable[str] = (), why: dict[str, str] | None = None,
                    cautious: bool = True) -> tuple[list[str], str | None]:
    """(node IDs in one test file that use a tainted name, or a whole-file reason).

    facts: file_facts of the file. classes: test classes of this file whose own body
    changed outside their methods (a class attribute, a class-level pytestmark): each runs
    as one node, path::Class (card 1421). why, when given, gets each picked node's reason:
    the changed names it uses (card 1414)."""
    why = {} if why is None else why
    classes = set(classes)

    def _said(hit: set[str]) -> str:
        return "uses " + ", ".join(sorted({n.lstrip(".") for n in hit}))

    # unsure: what it imports, or which fixture a parameter feeds; the direct set picks
    # by the names it can see, --cautious runs the file whole
    if cautious and facts["dynamic"]:
        return [path], "imports by a computed name"
    if cautious and facts["indirect"]:
        return [path], "parametrize indirect="
    if not facts["parses"]:
        return [path], "does not parse"
    fx = (fixtures or set()) | set(facts["fixtures"])

    def _uses(sets: list[list[str]]) -> set[str]:
        uses, weak, asked = sets
        got = set(uses)
        if not cautious:
            got -= set(weak)  # a string or keyword is not a call
        return got | (set(asked) & fx)
    out: list[str] = []
    for item in facts["items"]:
        name = item[1]
        if item[0] == "def":
            hit = _uses(item[2]) & tainted
            if hit or name in tainted:
                out.append(f"{path}::{name}")
                why[out[-1]] = _said(hit) if hit else "changed"
            continue
        hit = _uses(item[2]) & tainted | set(item[3]) & tainted
        if name in classes or hit:
            out.append(f"{path}::{name}")
            why[out[-1]] = "its class body changed" if name in classes else (
                "its class body or a helper method " + _said(hit))
            continue
        for mname, sets in item[4]:
            hit = _uses(sets) & tainted
            if hit or "." + mname in tainted:
                out.append(f"{path}::{name}::{mname}")
                why[out[-1]] = _said(hit) if hit else "changed"
    return out, None


class TestUsesReader(BaseReader):
    """The view of a Python test file that pick_from_facts reads: file_facts(text, roots)."""

    __test__ = False  # not a pytest class
    name = "file_facts"
    version = _PARSE_VERSION
    code = (__name__,)

    def parts(self, sources, path, roots=None):
        return [sources.blob(path), self.version, list(sys.version_info[:2]),
                None if roots is None else sorted(roots)]

    def build(self, path, data, roots=None):
        return file_facts(data, roots)


def file_facts_in(src: Mapping[str, bytes], paths: Iterable[str],
                  roots: frozenset[str] | None = None) -> dict[str, dict]:
    """path -> file_facts of src[path], each kept by its blob id when src is a Sources (card
    1592): a file whose facts the store holds is not read, and the misses are read in one batch."""
    from rco.core.sources import Sources
    paths = [p for p in paths if p in src]
    if not isinstance(src, Sources):
        return {p: file_facts(src[p], roots) for p in paths}
    return cast("dict[str, dict]", src.reader.like(TestUsesReader).get(src, paths, roots=roots))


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
                 paths: Sequence[str] = (), cautious: bool = False) -> Nodes:
    """Narrow the selected test files to node IDs; pure, for tests.

    files: changed files plus everything that imports them (the file-level reach).
    rev: imported path -> paths that import it, at BASE and HEAD.
    scans: changed path -> Python files that walk or glob its directory (tree_scans).
    paths: every path at HEAD (cautious reads the test data a test names for keys).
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
    lang_names = go_names | js_names | java_names | rust_names
    lang_own = {**go_own, **js_own, **java_own, **rust_own}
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


# --- Paths a Python file resolves inside the repo (card 1410) ---------------------
#
# A test that walks the source tree (`SRC.rglob("*.py")`, `os.walk(ROOT / "src")`)
# reads files it never names, so a new module reaches it through no import and
# no name. The paths are read off the AST: `__file__` and what is derived from it
# (`.parent`, `.parents[k]`, `.resolve()`, `/ "src"`, `os.path.dirname`,
# `os.path.join`), `Path()`, `Path("rel")` and `Path.cwd()` (pytest runs at the
# repo root), through module-level and local names. A path built from a
# parameter (`tmp_path`) is not the repo's.

_SCAN_ATTRS = {"rglob": None, "glob": None, "iterdir": "*", "walk": "*"}
_SCAN_FUNCS = {"walk", "listdir", "scandir"}  # os.*
_GLOB_FUNCS = {"glob", "iglob"}  # glob.*


@dataclass(frozen=True, slots=True)
class Scan:
    key: str  # the unit (as parse cuts it) that walks the tree
    root: str  # repo-relative directory it walks ("" is the repo root)
    pattern: str  # file-name pattern ("*" for every file)


def _join(base: str | None, part: str) -> str | None:
    if base is None:
        return None
    out = posixpath.normpath(posixpath.join(base, part)) if part else base
    return None if out == ".." or out.startswith("../") or out.startswith("/") else ("" if out == "." else out)


def _up(p: str | None, k: int = 1) -> str | None:
    for _ in range(k):
        if p is None or p == "":
            return None  # above the repo
        p = p.rsplit("/", 1)[0] if "/" in p else ""
    return p


def _fname(f: ast.AST) -> str:
    return getattr(f, "id", getattr(f, "attr", ""))


def _repo_path(e: ast.AST, here: str, env: Mapping[str, str]) -> str | None:
    """The repo-relative path e evaluates to, or None when it is not one (or unknown)."""
    if isinstance(e, ast.Name):
        return here if e.id == "__file__" else env.get(e.id)
    if isinstance(e, ast.Attribute):
        if e.attr == "__file__" and isinstance(e.value, ast.Name):
            return env.get("__file__:" + e.value.id)  # an imported in-repo module (_modules)
        if e.attr == "parent":
            return _up(_repo_path(e.value, here, env))
        return None
    if isinstance(e, ast.Subscript) and isinstance(e.value, ast.Attribute) and e.value.attr == "parents" \
            and isinstance(e.slice, ast.Constant) and isinstance(e.slice.value, int):
        return _up(_repo_path(e.value.value, here, env), e.slice.value + 1)
    if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
        base = _repo_path(e.left, here, env)
        r = e.right
        if isinstance(r, ast.Constant) and isinstance(r.value, str):
            return _join(base, r.value)
        sub = _repo_path(r, here, env) if base is not None else None
        return None if sub is None else _join(base, sub)
    if isinstance(e, ast.Call):
        f, name = e.func, _fname(e.func)
        if isinstance(f, ast.Attribute) and name in ("resolve", "absolute", "expanduser", "joinpath"):
            p = _repo_path(f.value, here, env)
            for a in e.args if name == "joinpath" else ():
                p = _join(p, a.value) if isinstance(a, ast.Constant) and isinstance(a.value, str) else None
            return p
        if name in ("cwd", "getcwd"):
            return ""
        if name in ("Path", "PurePath", "PosixPath"):
            p: str | None = ""
            for a in e.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    p = _join(p, a.value)
                else:
                    sub = _repo_path(a, here, env)
                    p = None if sub is None else (sub if p == "" else _join(p, sub))
            return p
        if name in ("dirname", "abspath", "realpath", "normpath") and e.args:
            p = _repo_path(e.args[0], here, env)
            return _up(p) if name == "dirname" else p
        if name == "join" and e.args and isinstance(f, ast.Attribute) and _fname(f.value) == "path":
            p = _repo_path(e.args[0], here, env)
            for a in e.args[1:]:
                p = _join(p, a.value) if isinstance(a, ast.Constant) and isinstance(a.value, str) else None
            return p
        if name == "str" and len(e.args) == 1:
            return _repo_path(e.args[0], here, env)
    return None


def _env(stmts: Iterable[ast.AST], here: str, env: dict[str, str]) -> dict[str, str]:
    """env plus every simple `name = <repo path>` assignment under stmts, in order."""
    env = dict(env)
    for s in stmts:
        for n in ast.walk(s):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
                p = _repo_path(n.value, here, env)
                for t in tgts:
                    if isinstance(t, ast.Name):
                        if p is None:
                            env.pop(t.id, None)
                        else:
                            env[t.id] = p
    return env


def _split_glob(pat: str) -> tuple[str, str]:
    """`src/**/*.py` -> ("src", "*.py"): the fixed directory, then the file-name pattern."""
    parts = pat.split("/")
    fixed = []
    for part in parts[:-1]:
        if any(c in part for c in "*?["):
            break
        fixed.append(part)
    return "/".join(fixed), parts[-1] or "*"


def _scans_in(node: ast.AST, here: str, env: Mapping[str, str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for n in ast.walk(node):
        if not isinstance(n, ast.Call):
            continue
        f, name = n.func, _fname(n.func)
        if isinstance(f, ast.Attribute) and name in _SCAN_ATTRS and not (
                isinstance(f.value, ast.Name) and f.value.id in ("os", "glob")):
            root = _repo_path(f.value, here, env)
            if root is None:
                continue
            pat = _SCAN_ATTRS[name]
            if pat is None:
                a = n.args[0] if n.args else None
                pat = a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else "*"
            sub, pat = _split_glob(pat)
            out.append((_join(root, sub) or "", pat))
        elif name in _SCAN_FUNCS and isinstance(f, ast.Attribute) and _fname(f.value) == "os":
            a = n.args[0] if n.args else None
            root = ("" if a is None else _join("", a.value) if isinstance(a, ast.Constant)
                    and isinstance(a.value, str) else _repo_path(a, here, env))
            if root is not None:
                out.append((root, "*"))
        elif name in _GLOB_FUNCS and n.args and (isinstance(f, ast.Name) or _fname(getattr(f, "value", f)) == "glob"):
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                sub, pat = _split_glob(a.value)
                out.append((_join("", sub) or "", pat))
            elif isinstance(a, ast.Call) and _fname(a.func) == "join" and a.args:
                root = _repo_path(a.args[0], here, env)
                rest = [x.value for x in a.args[1:] if isinstance(x, ast.Constant) and isinstance(x.value, str)]
                if root is not None:
                    sub, pat = _split_glob("/".join(rest) if len(rest) == len(a.args) - 1 else "*")
                    out.append((_join(root, sub) or "", pat))
    return [(r, p) for r, p in out if r is not None]


def _cut(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """(unit key, node) as parse cuts a module (the docstring and entry point left out)."""
    out: list[tuple[str, ast.AST]] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((f"def:{stmt.name}", stmt))
        elif isinstance(stmt, ast.ClassDef):
            for m in stmt.body:
                key = (f"def:{stmt.name}.{m.name}" if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                       else f"class:{stmt.name}")
                out.append((key, m))
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)) or _main_guard(stmt):
            continue
        elif (names := _targets(stmt)) is not None:
            out.append(("assign:" + ",".join(names), stmt))
        else:
            out.append(("module", stmt))
    return out


def _modules(tree: ast.Module, paths: Iterable[str]) -> dict[str, str]:
    """`__file__:<alias>` -> repo path of each top-level import of an in-repo module
    (`Path(pkg.__file__).parent`); paths: the repo's files."""
    have = paths if isinstance(paths, (set, frozenset, Mapping)) else set(paths)
    out: dict[str, str] = {}
    for stmt in tree.body:
        pairs: list[tuple[str, str]] = []
        if isinstance(stmt, ast.Import):
            pairs = [(a.asname or a.name.split(".")[0], a.name if a.asname else a.name.split(".")[0])
                     for a in stmt.names]
        elif isinstance(stmt, ast.ImportFrom) and stmt.module and not stmt.level:
            pairs = [(a.asname or a.name, f"{stmt.module}.{a.name}") for a in stmt.names]
        for alias, dotted in pairs:
            d = dotted.replace(".", "/")
            for cand in (f"{pre}{d}{suf}" for pre in ("", "src/", "lib/") for suf in ("/__init__.py", ".py")):
                if cand in have:
                    out["__file__:" + alias] = cand
                    break
    return out


class TreeReader(BaseReader):
    """The view of a Python file that is the directories it walks or globs: tree_scans as [key, root, pattern]."""

    name = "tree_scans"
    code = ("rco.ci.affected", __name__)

    def parts(self, sources, path, fp="", src=None):
        return [path, sources.blob(path), fp]

    def build(self, path, data, fp="", src=None):  # src: the repo's paths, to resolve `pkg.__file__`
        return [[x.key, x.root, x.pattern] for x in tree_scans(path, data, src or ())]


def tree_scans_in(src: Mapping[str, bytes], paths: Iterable[str]) -> dict[str, list[Scan]]:
    """path -> tree_scans(path, src[path], src), each kept by its blob id when src is a Sources
    (card 1592), so a file the store holds is not read. rco.ci.affected.scanners shares the values."""
    from rco.core.sources import Sources, paths_key
    paths = list(paths)
    if not isinstance(src, Sources):
        return {p: tree_scans(p, src[p], src) for p in paths}
    got = src.reader.like(TreeReader).get(src, paths, fp=paths_key(src), src=src)
    return {p: [Scan(*x) for x in v] for p, v in cast("dict[str, list]", got).items()}


def tree_scans(path: str, text: bytes, paths: Iterable[str] = ()) -> list[Scan]:
    """The directories in the repo a Python file walks or globs, by unit.
    paths: the repo's files, to resolve `pkg.__file__` of an imported module."""
    if not _SCAN_HINT.search(text):
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    env = _env([s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                             ast.ClassDef))], path, _modules(tree, paths))
    out: list[Scan] = []
    for key, node in _cut(tree):
        local = _env(node.body, path, env) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else env
        out += [Scan(key, r, p) for r, p in _scans_in(node, path, local)]
    return out


def reads_repo(path: str, text: bytes) -> bool:
    """Whether a Python file builds a path inside the repo (from `__file__`, `Path("x")`,
    `Path.cwd()`) and so may read a file it names; a file that only builds paths from
    its arguments (`tmp_path / "README.md"`) names files it writes, not ours."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return True
    env = _env([s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                             ast.ClassDef))], path, {})
    if env:
        return True
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _repo_path(n, path, env) is not None:
            return True
        if isinstance(n, ast.Call) and _fname(n.func) == "open" and n.args \
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            return True
        if isinstance(n, ast.Name) and n.id == "__file__" or isinstance(n, ast.Attribute) and n.attr == "__file__":
            return True
    return False


def scanned(path: str, scans: Iterable[Scan]) -> list[Scan]:
    """The scans that see a changed path (it lies under the root and matches the pattern)."""
    name = path.rsplit("/", 1)[-1]
    return [s for s in scans if (s.root == "" or path.startswith(s.root + "/"))
            and fnmatch.fnmatchcase(name, s.pattern)]
