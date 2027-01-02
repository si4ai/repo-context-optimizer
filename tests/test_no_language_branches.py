"""No module outside rco/lang, rco/registry.py and rco/extract.py knows a language (card 1372).

A command asks rco.registry for a language's spec instead. This fails on an
if/elif or match over a language id, a dict keyed by two or more of them, a
scan()/pick() call with a literal language id, any other string constant
equal to a language id or a language file suffix (a named set, tuple, list
or frozenset of them included), and an import of a language package, by
absolute or relative import, or by a string given to importlib or __import__ (a relative import_module name plus a package argument included).
EXEMPT lists the constants that only look like one, each with how many times
it may appear and why: a new one in the same file fails.
"""
import ast
from pathlib import Path

import pytest

from rco.registry import LANGUAGES

SRC = Path(__file__).resolve().parents[1] / "src" / "rco"
INSIDE = ("registry", "extract.py")  # the registry and the extractor list read every language
PACKAGES = {p.name for p in (SRC / "lang").iterdir() if (p / "__init__.py").is_file()}
# lang ids, the SRCMODULE lang attrs some languages emit (fn_words keys), and the package dirs
IDS = {lang.name for lang in LANGUAGES} | {k for lang in LANGUAGES for k in lang.fn_words} | PACKAGES
EXTS = {e for lang in LANGUAGES for e in (*lang.exts, *lang.nocase_exts)}
EXEMPT: dict[tuple[str, str], tuple[int, str]] = {  # (file, constant) -> (times, reason)
    ("conform/traces.py", "ts"): (1, "the conform run-record timestamp key, not TypeScript"),
    ("conform/check_ci.py", ".sql"): (1, "the SQL file suffix that picks SQL state-store files for CI trigger coverage"),
    ("conform/python_ast.py", "python"): (1, "the CodeAdapter.language id matched against rco.registry lang_of, so conform names no suffix"),
    ("conform/sql.py", "sql"): (1, "the CodeAdapter.language id matched against rco.registry lang_of, so conform names no suffix"),
    ("conform/tla.py", "java"): (1, "the java executable that runs TLC, not a source language branch"),
    ("measure/events.py", "ts"): (1, "the events.jsonl timestamp key, not TypeScript"),
    ("measure/telemetry.py", "ts"): (1, "the telemetry.jsonl timestamp key, not TypeScript"),
    ("prose/derive/words.py", "go"): (1, "a word _KW never counts as a call (Go's go statement among them)"),
    ("ci/live.py", "rco.lang.sql.extract"): (1, "rco verify --schema reads a SQL schema dump"),
    ("ci/live.py", ".sql"): (1, "the synthetic path of a SQL schema dump given on the command line, not a repo file"),
    ("ci/nodes/reach.py", ".py"): (1, "pytest node IDs: rco tests narrows Python test files with ast, pytest only (card 1410)"),
    ("ci/nodes/facts.py", ".py"): (1, "pytest node IDs: rco tests narrows Python test files with ast, pytest only (card 1410)"),
    ("ci/nodes/select.py", ".py"): (10, "pytest node IDs: rco tests narrows Python test files with ast, pytest only (card 1410)"),
    ("ci/nodes/scans.py", ".py"): (1, "pytest node IDs: rco tests narrows Python test files with ast, pytest only (card 1410)"),
    ("ci/fingerprint.py", ".py"): (3, "fingerprint entry reach reads Python with rco.ci.nodes, as rco tests narrows Python only"),
    ("ci/suspects/deps.py", "python"): (1, "Poetry's own python key in a dependency table is the interpreter version, not a package (card 1466)"),
    ("core/doclinks/types.py", ".py"): (1, "doc links read Python docstrings with ast, and a script command `ci/x.py` is written `x.py` in docs (card 1488)"),
    ("core/doclinks/mentions.py", "python"): (1, "a ```python fence holds code names, a shell fence holds commands (card 1488)"),
    ("core/doclinks/mentions.py", "sh"): (1, "a fence tagged sh holds a command line, so a bare word in it is not a code name (card 1553)"),
    ("core/doclinks/mentions.py", "powershell"): (1, "a fence tagged powershell holds a command line, as sh does (card 1553)"),
    ("ci/data_readers.py", ".py"): (2, "Python walks and globs resolve through rco.ci.nodes.tree_scans with ast; the other languages read glob literals (card 1626)"),
    ("ci/affected/path_classes.py", ".py"): (1, "rco tests reads Python readers and tree walks with ast, pytest only (card 1410)"),
    ("ci/affected/path_readers.py", ".py"): (2, "rco tests reads Python readers and tree walks with ast, pytest only (card 1410)"),
    ("core/docsync/constants.py", "sh"): (2, "a file extension and a fence tag that holds a command line, as in doclinks (card 1611)"),
    ("core/docsync/constants.py", "js"): (1, "a file extension in _FILE_EXTS, so a doc path like app.js is read as a file (card 1611)"),
    ("core/docsync/constants.py", "ts"): (1, "a file extension in _FILE_EXTS, so a doc path like app.ts is read as a file (card 1611)"),
    ("core/docsync/constants.py", "css"): (1, "a file extension in _FILE_EXTS, so a doc path like app.css is read as a file (card 1611)"),
    ("core/docsync/constants.py", "sql"): (1, "a file extension in _FILE_EXTS, so a doc path like schema.sql is read as a file (card 1611)"),
    ("core/docsync/diff_scope.py", ".py"): (1, "the Python module file suffix used to find a deleted module's file (card 1611)"),
}


def _literals(n: ast.AST) -> list[object]:
    if isinstance(n, ast.Constant):
        return [n.value]
    return [e.value for e in getattr(n, "elts", ()) if isinstance(e, ast.Constant)]


def _branches(tree: ast.AST) -> list[tuple[int, str]]:
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare):
            if any(v in IDS for c in (n.left, *n.comparators) for v in _literals(c)):
                out.append((n.lineno, ast.unparse(n)))
        elif isinstance(n, ast.MatchValue):
            if any(v in IDS for v in _literals(n.value)):
                out.append((n.lineno, ast.unparse(n.value)))
        elif isinstance(n, ast.Dict):
            if len({k.value for k in n.keys if isinstance(k, ast.Constant)} & IDS) >= 2:
                out.append((n.lineno, "a dict keyed by language ids"))
        elif isinstance(n, ast.Call):
            name = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if name in ("scan", "pick") and any(v in IDS for a in n.args for v in _literals(a)):
                out.append((n.lineno, ast.unparse(n)))
    return out


def _pkg_parts(rel: str) -> list[str]:
    return ["rco", *rel.split("/")[:-1]]


def _imported(n: ast.AST, rel: str) -> list[str]:
    """Absolute dotted names an import statement brings in, a relative one resolved against rel."""
    if isinstance(n, ast.Import):
        return [a.name for a in n.names]
    if not isinstance(n, ast.ImportFrom):
        return []
    base = _pkg_parts(rel)
    if n.level:
        base = base[:len(base) - (n.level - 1)]
        mod = ".".join([*base, *([n.module] if n.module else [])])
    else:
        mod = n.module or ""
    return [mod] + ([f"{mod}.{a.name}" for a in n.names] if mod == "rco.lang" else [])


def _is_lang_package(dotted: str) -> bool:
    parts = dotted.split(".")
    return parts[:2] == ["rco", "lang"] and len(parts) > 2 and parts[2] in PACKAGES


def _const_str(n: ast.AST | None) -> str | None:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    return None


def _importlib_resolved(n: ast.AST) -> list[str]:
    """A relative name given to importlib.import_module, resolved against its package argument."""
    if not isinstance(n, ast.Call):
        return []
    name = getattr(n.func, "id", getattr(n.func, "attr", ""))
    if name != "import_module":
        return []
    mod = _const_str(n.args[0]) if n.args else None
    pkg = _const_str(n.args[1]) if len(n.args) > 1 else None
    for kw in n.keywords:
        if kw.arg == "name":
            mod = _const_str(kw.value)
        elif kw.arg == "package":
            pkg = _const_str(kw.value)
    if not mod or not mod.startswith("."):
        return []
    if not pkg:
        return []
    level = len(mod) - len(mod.lstrip("."))
    rest = mod[level:]
    parts = pkg.split(".")
    if level - 1 > len(parts):
        return []
    if level > 1:
        parts = parts[: len(parts) - (level - 1)]
    if rest:
        parts = [*parts, *rest.split(".")]
    return [".".join(p for p in parts if p)]


def _knows(tree: ast.AST, rel: str = "x.py") -> list[tuple[int, str]]:
    """Language ids and suffixes as constants, imports of a language package, and a string that
    names one (importlib.import_module, __import__, including a relative import_module name)."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            if n.value in IDS or n.value in EXTS or _is_lang_package(n.value):
                out.append((n.lineno, n.value))
        for mod in _imported(n, rel):
            if _is_lang_package(mod):
                out.append((n.lineno, mod))
        for mod in _importlib_resolved(n):
            if _is_lang_package(mod):
                out.append((n.lineno, mod))
    return out


def _outside() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py")
                  if p.relative_to(SRC).parts[0] not in ("lang", "registry") and p.relative_to(SRC).as_posix() not in INSIDE)


def _texts() -> dict[str, str]:
    return {p.relative_to(SRC).as_posix(): p.read_text(encoding="utf-8") for p in _outside()}


def _found(check, texts: dict[str, str], exempt=EXEMPT) -> list[str]:
    """One line per hit outside the exemptions: a file's constant is exempt only up to its count."""
    out = []
    for rel, text in texts.items():
        seen: dict[str, int] = {}
        for ln, what in check(ast.parse(text), rel):
            seen[what] = seen.get(what, 0) + 1
            if seen[what] > exempt.get((rel, what), (0, ""))[0]:
                out.append(f"src/rco/{rel}:{ln}: {what}")
    return out


def _branches_in(tree: ast.AST, rel: str) -> list[tuple[int, str]]:
    return _branches(tree)


def test_no_module_outside_lang_and_the_registry_branches_on_a_language_id():
    found = _found(_branches_in, _texts())
    assert not found, "look the rule up with rco.registry.pick instead:\n" + "\n".join(found)


def test_no_module_outside_lang_and_the_registry_names_a_language_or_imports_one():
    found = _found(_knows, _texts())
    assert not found, ("move it into the language's spec (rco.lang.<language>) and read it through "
                       "rco.registry, or add an EXEMPT entry with the reason:\n" + "\n".join(found))


def test_every_exemption_is_still_needed_exactly_as_often_as_it_says():
    seen: dict[tuple[str, str], int] = {}
    for rel, text in _texts().items():
        for _, what in _knows(ast.parse(text), rel):
            seen[(rel, what)] = seen.get((rel, what), 0) + 1
    off = {k: (want[0], seen.get(k, 0)) for k, want in EXEMPT.items() if seen.get(k, 0) != want[0]}
    assert not off, f"fix the EXEMPT counts (listed, found): {off}"
    assert all(why.strip() for _, why in EXEMPT.values())


def test_the_check_sees_each_kind_of_branch():
    src = ('if lang == "go": pass\n'
           'x = {"js": 1, "rust": 2}\n'
           's = scan(t, "php")\n'
           'match lang:\n    case "kotlin": pass\n'
           'ok = lang == "python" or {"js": 1}\n')
    assert [ln for ln, _ in _branches(ast.parse(src))] == [1, 2, 3, 5, 6]


@pytest.mark.parametrize("src, rel, want", [
    ('LANGS = {"go", "rust"}\n', "x.py", ["go", "rust"]),
    ('LANGS = ("kotlin",)\n', "x.py", ["kotlin"]),
    ('LANGS = ["csharp"]\n', "x.py", ["csharp"]),
    ('LANGS = frozenset({"python"})\n', "x.py", ["python"]),
    ('SUFFIXES = (".py", ".psm1")\n', "x.py", [".py", ".psm1"]),
    ('kind = "sql"\n', "x.py", ["sql"]),
    ("import rco.lang.go.edges\n", "x.py", ["rco.lang.go.edges"]),
    ("from rco.lang.python.extract import first_doc_line\n", "x.py", ["rco.lang.python.extract"]),
    ("from rco.lang import java\n", "x.py", ["rco.lang.java"]),
    ("from rco.lang.common import is_public\nfrom rco.lang.spec import Language\n", "x.py", []),
    ('name = "golang"; ext = ".pyc"\n', "x.py", []),
    # relative imports resolve against the file's package (W1)
    ("from ..lang.go import edges\n", "core/refs.py", ["rco.lang.go"]),
    ("from ..lang import go\n", "core/refs.py", ["rco.lang.go"]),
    ("from ...lang.java import x\n", "ci/sub/y.py", ["rco.lang.java"]),
    ("from .lang import rust\n", "z.py", ["rco.lang.rust"]),
    ("from ..lang.common import is_public\n", "core/refs.py", []),
    ("from . import lang\n", "z.py", []),
    # a string handed to importlib or __import__ (W1)
    ('importlib.import_module("rco.lang.go.edges")\n', "x.py", ["rco.lang.go.edges"]),
    ('__import__("rco.lang.php")\n', "x.py", ["rco.lang.php"]),
    ('importlib.import_module("rco.lang.common")\n', "x.py", []),
    # a relative import_module name plus a package argument (W-a)
    ('importlib.import_module(".go.edges", "rco.lang")\n', "x.py", ["rco.lang.go.edges"]),
    ('importlib.import_module(".go.edges", package="rco.lang")\n', "x.py", ["rco.lang.go.edges"]),
    ('importlib.import_module("..java.extract", "rco.lang.foo")\n', "x.py", ["rco.lang.java.extract"]),
    ('importlib.import_module(".common", "rco.lang")\n', "x.py", []),
    # the name= keyword (card 1380)
    ('importlib.import_module(name=".go.edges", package="rco.lang")\n', "x.py", ["rco.lang.go.edges"]),
    ('importlib.import_module(name="rco.lang.go.edges")\n', "x.py", ["rco.lang.go.edges"]),
])
def test_the_check_sees_each_way_to_name_a_language(src, rel, want):
    assert sorted(what for _, what in _knows(ast.parse(src), rel)) == sorted(want)


def test_an_exemption_covers_only_as_many_hits_as_its_count():
    # a second "go" in the exempt file, or a first one in another, is a violation (W2)
    exempt = {("prose/derive.py", "go"): (1, "a call keyword")}
    one = {"prose/derive.py": 'KW = {"go", "if"}\n'}
    two = {"prose/derive.py": 'KW = {"go", "if"}\nOTHER = frozenset({"go"})\n'}
    other = {"prose/derive.py": 'KW = {"go"}\n', "prose/mine.py": 'X = {"go"}\n'}
    assert _found(_knows, one, exempt) == []
    assert [f.split(": ")[0] for f in _found(_knows, two, exempt)] == ["src/rco/prose/derive.py:2"]
    assert [f.split(": ")[0] for f in _found(_knows, other, exempt)] == ["src/rco/prose/mine.py:1"]
    assert len(_found(_knows, one, {})) == 1


def test_a_relative_language_import_in_a_module_outside_lang_fails():
    texts = {"core/refs.py": "from ..lang.go import edges\n", "core/ok.py": "from ..lang.common import is_public\n"}
    got = _found(_knows, texts, {})
    assert [g.split(": ")[0] for g in got] == ["src/rco/core/refs.py:1"]


def test_a_mutant_that_only_reads_positional_import_module_args_is_killed():
    """A checker that ignores name= misses import_module(name=..., package=...); the real one does not."""
    src = 'importlib.import_module(name=".go.edges", package="rco.lang")\n'
    tree = ast.parse(src)
    assert [what for _, what in _knows(tree, "x.py")] == ["rco.lang.go.edges"]

    def positional_only(n: ast.AST) -> list[str]:
        if not isinstance(n, ast.Call):
            return []
        name = getattr(n.func, "id", getattr(n.func, "attr", ""))
        if name != "import_module":
            return []
        mod = _const_str(n.args[0]) if n.args else None
        if not mod or not mod.startswith("."):
            return []
        pkg = _const_str(n.args[1]) if len(n.args) > 1 else None
        for kw in n.keywords:
            if kw.arg == "package":
                pkg = _const_str(kw.value)
        if not pkg:
            return []
        level = len(mod) - len(mod.lstrip("."))
        rest = mod[level:]
        parts = pkg.split(".")
        if level > 1:
            parts = parts[: len(parts) - (level - 1)]
        if rest:
            parts = [*parts, *rest.split(".")]
        return [".".join(p for p in parts if p)]

    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call))
    assert positional_only(call) == []  # the mutant misses it
    assert _importlib_resolved(call) == ["rco.lang.go.edges"]
