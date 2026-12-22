"""Python AST cutting, prose stripping, and cached ParseReader for rco.ci.nodes."""
from __future__ import annotations

import ast
import hashlib
import re
from typing import Iterable, Mapping, Sequence

from rco.ci.nodes.model import (
    Module,
    Unit,
    _DYNAMIC,
    _INDIRECT,
    _SCAN_HINT,
    _WRAPPERS,
    _is_fixture,
    _main_guard,
    _reach,
    _requests,
    _targets,
    _uses,
    _uses_in,
)
from rco.core import textio
from rco.core.reader import BaseReader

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
