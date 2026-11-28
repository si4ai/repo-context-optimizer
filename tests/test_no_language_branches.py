"""No module outside rco/lang and rco/registry.py branches on a language id (card 1372).

A command asks rco.registry for a language's spec instead; this fails on an
if/elif or match over a language id, a dict keyed by two or more of them, or
a scan()/pick() call with a literal language id.
"""
import ast
from pathlib import Path

from rco.registry import LANGUAGES

SRC = Path(__file__).resolve().parents[1] / "src" / "rco"
# lang ids plus the SRCMODULE lang attrs some languages emit (fn_words keys)
IDS = {lang.name for lang in LANGUAGES} | {k for lang in LANGUAGES for k in lang.fn_words}


def _literals(n: ast.AST) -> list[object]:
    if isinstance(n, ast.Constant):
        return [n.value]
    return [e.value for e in getattr(n, "elts", ()) if isinstance(e, ast.Constant)]


def _hits(tree: ast.AST) -> list[tuple[int, str]]:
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


def _outside() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py")
                  if p.relative_to(SRC).parts[0] != "lang" and p.relative_to(SRC).as_posix() != "registry.py")


def test_no_module_outside_lang_and_the_registry_branches_on_a_language_id():
    found = [f"src/rco/{p.relative_to(SRC).as_posix()}:{ln}: {what}"
             for p in _outside() for ln, what in _hits(ast.parse(p.read_text(encoding="utf-8")))]
    assert not found, "look the rule up with rco.registry.pick instead:\n" + "\n".join(found)


def test_the_check_sees_each_kind_of_branch():
    src = ('if lang == "go": pass\n'
           'x = {"js": 1, "rust": 2}\n'
           's = scan(t, "php")\n'
           'match lang:\n    case "kotlin": pass\n'
           'ok = lang == "python" or {"js": 1}\n')
    assert [ln for ln, _ in _hits(ast.parse(src))] == [1, 2, 3, 5]
