"""Per-test-file fact extraction, path-key matching, and cached TestUsesReader."""
from __future__ import annotations

import ast
import functools
import re
import sys
from typing import Iterable, Mapping, Sequence, cast

from rco.ci.nodes.model import (
    Module,
    Unit,
    _DYNAMIC,
    _IDENT,
    _INDIRECT,
    _requests,
    _uses,
    _uses_in,
)
from rco.ci.nodes.parser import _PARSE_VERSION, _module_aliases, _outside, _parse_cached, parse, parse_in
from rco.ci.nodes.reach import (
    _BUILTIN_METHODS,
    _asks,
    _imported,
    _own,
    _qualified,
    _qualified_names,
    _reach_direct,
    _regrow,
    _units,
    attribute_names,
    fixture_names,
    polymorphic,
    seed_names,
)
from rco.core import textio
from rco.core.reader import BaseReader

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
    code = (__package__,)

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
