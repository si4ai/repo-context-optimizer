"""AST unit/module models and name-use extraction for pytest node selection."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Iterable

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

