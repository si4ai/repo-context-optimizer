"""No module outside rco/lang, rco/registry.py and rco/extract.py knows a language (card 1372).

A command asks rco.registry for a language's spec instead. This fails on an
if/elif or match over a language id, a dict keyed by two or more of them, a
scan()/pick() call with a literal language id, any other string constant
equal to a language id or a language file suffix (a named set, tuple, list
or frozenset of them included), and an import of a language package.
EXEMPT lists the constants that only look like one, each with its reason.
"""
import ast
from pathlib import Path

import pytest

from rco.registry import LANGUAGES

SRC = Path(__file__).resolve().parents[1] / "src" / "rco"
INSIDE = ("registry.py", "extract.py")  # the registry and the extractor list read every language
PACKAGES = {p.name for p in (SRC / "lang").iterdir() if (p / "__init__.py").is_file()}
# lang ids, the SRCMODULE lang attrs some languages emit (fn_words keys), and the package dirs
IDS = {lang.name for lang in LANGUAGES} | {k for lang in LANGUAGES for k in lang.fn_words} | PACKAGES
EXTS = {e for lang in LANGUAGES for e in (*lang.exts, *lang.nocase_exts)}
EXEMPT = {
    ("measure/bypass.py", "ts"): "the events.jsonl timestamp key, not TypeScript",
    ("measure/events.py", "ts"): "the events.jsonl timestamp key, not TypeScript",
    ("prose/derive.py", "go"): "a word _KW never counts as a call (Go's go statement among them)",
    ("ci/live.py", "rco.lang.sql.extract"): "rco live --schema reads a SQL schema dump",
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


def _imported(n: ast.AST) -> list[str]:
    if isinstance(n, ast.Import):
        return [a.name for a in n.names]
    if isinstance(n, ast.ImportFrom) and n.module and not n.level:
        return [n.module] + ([f"{n.module}.{a.name}" for a in n.names] if n.module == "rco.lang" else [])
    return []


def _knows(tree: ast.AST) -> list[tuple[int, str]]:
    """Language ids and suffixes as constants, and imports of a language package."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and (n.value in IDS or n.value in EXTS):
            out.append((n.lineno, n.value))
        for mod in _imported(n):
            parts = mod.split(".")
            if parts[:2] == ["rco", "lang"] and len(parts) > 2 and parts[2] in PACKAGES:
                out.append((n.lineno, mod))
    return out


def _outside() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py")
                  if p.relative_to(SRC).parts[0] != "lang" and p.relative_to(SRC).as_posix() not in INSIDE)


def _found(check) -> list[str]:
    out = []
    for p in _outside():
        rel = p.relative_to(SRC).as_posix()
        for ln, what in check(ast.parse(p.read_text(encoding="utf-8"))):
            if (rel, what) not in EXEMPT:
                out.append(f"src/rco/{rel}:{ln}: {what}")
    return out


def test_no_module_outside_lang_and_the_registry_branches_on_a_language_id():
    found = _found(_branches)
    assert not found, "look the rule up with rco.registry.pick instead:\n" + "\n".join(found)


def test_no_module_outside_lang_and_the_registry_names_a_language_or_imports_one():
    found = _found(_knows)
    assert not found, ("move it into the language's spec (rco.lang.<language>) and read it through "
                       "rco.registry, or add an EXEMPT entry with the reason:\n" + "\n".join(found))


def test_every_exemption_is_still_needed():
    seen = {(p.relative_to(SRC).as_posix(), what)
            for p in _outside() for _, what in _knows(ast.parse(p.read_text(encoding="utf-8")))}
    assert set(EXEMPT) <= seen, f"drop the stale EXEMPT entries: {sorted(set(EXEMPT) - seen)}"


def test_the_check_sees_each_kind_of_branch():
    src = ('if lang == "go": pass\n'
           'x = {"js": 1, "rust": 2}\n'
           's = scan(t, "php")\n'
           'match lang:\n    case "kotlin": pass\n'
           'ok = lang == "python" or {"js": 1}\n')
    assert [ln for ln, _ in _branches(ast.parse(src))] == [1, 2, 3, 5, 6]


@pytest.mark.parametrize("src, want", [
    ('LANGS = {"go", "rust"}\n', ["go", "rust"]),
    ('LANGS = ("kotlin",)\n', ["kotlin"]),
    ('LANGS = ["csharp"]\n', ["csharp"]),
    ('LANGS = frozenset({"python"})\n', ["python"]),
    ('SUFFIXES = (".py", ".psm1")\n', [".py", ".psm1"]),
    ('kind = "sql"\n', ["sql"]),
    ("import rco.lang.go.edges\n", ["rco.lang.go.edges"]),
    ("from rco.lang.python.extract import module_name\n", ["rco.lang.python.extract"]),
    ("from rco.lang import java\n", ["rco.lang.java"]),
    ("from rco.lang.common import is_public\nfrom rco.lang.spec import Language\n", []),
    ('name = "golang"; ext = ".pyc"\n', []),
])
def test_the_check_sees_each_way_to_name_a_language(src, want):
    assert sorted(what for _, what in _knows(ast.parse(src))) == sorted(want)
