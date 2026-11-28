"""tests/ mirrors src/rco: every module of a moved package has its tests (card 1372).

The rule: src/rco/<dir>/<name>.py is tested in tests/<dir>/test_<name>.py or
in tests/<dir>/test_<name>_<topic>.py. A language package's __init__.py (its
LANGUAGE spec) is tested in tests/<dir>/test_language.py; an __init__.py that
holds only a docstring needs no test. MIRRORED lists the packages moved so
far; each step of card 1372 adds its own. EXEMPT names a module with no tests
of its own, and why.
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "rco"
TESTS = ROOT / "tests"

MIRRORED = ("lang", "core", "measure", "ci")  # packages under src/rco whose modules must have tests
TOP_LEVEL = ("registry.py",)  # modules directly under src/rco moved by card 1372
EXEMPT: dict[str, str] = {}  # "pkg/module.py": "why it has no test file of its own"


def _docstring_only(path: Path) -> bool:
    body = ast.parse(path.read_text(encoding="utf-8")).body
    return all(isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) for n in body)


def _modules() -> list[str]:
    out = list(TOP_LEVEL)
    for pkg in MIRRORED:
        out += sorted(p.relative_to(SRC).as_posix() for p in (SRC / pkg).rglob("*.py"))
    return [m for m in out if not (m.endswith("__init__.py") and _docstring_only(SRC / m))]


def _stem(rel: str) -> str:
    p = Path(rel)
    return "language" if p.name == "__init__.py" else p.stem


def _tests_for(rel: str) -> list[Path]:
    d = TESTS / Path(rel).parent
    stem = _stem(rel)
    return sorted(t for t in d.glob("test_*.py")
                  if t.stem == f"test_{stem}" or t.stem.startswith(f"test_{stem}_"))


def test_every_mirrored_module_has_its_tests_or_a_documented_exemption():
    missing = [f"{m} -> tests/{Path(m).parent.as_posix()}/test_{_stem(m)}.py" for m in _modules()
               if m not in EXEMPT and not _tests_for(m)]
    assert not missing, "add the test file or an EXEMPT entry with the reason:\n" + "\n".join(missing)


def test_exemptions_name_real_modules_with_a_reason():
    for m, why in EXEMPT.items():
        assert (SRC / m).is_file() and why.strip(), m


def test_no_test_file_under_a_mirrored_package_points_at_a_missing_module():
    owned = {t for m in _modules() for t in _tests_for(m)}
    for pkg in MIRRORED:
        for t in sorted((TESTS / pkg).rglob("test_*.py")):
            assert t in owned, f"{t.relative_to(ROOT)} mirrors no module under src/rco/{pkg}"


def test_mirrored_test_packages_import_without_basename_clashes():
    assert (TESTS / "__init__.py").is_file()
    for pkg in MIRRORED:
        for d in sorted({p.parent for p in (TESTS / pkg).rglob("test_*.py")}):
            assert (d / "__init__.py").is_file(), f"{d.relative_to(ROOT)} needs __init__.py"


def test_the_rule_sees_a_module_with_no_tests(tmp_path, monkeypatch):
    (tmp_path / "src" / "rco" / "core").mkdir(parents=True)
    (tmp_path / "src" / "rco" / "core" / "__init__.py").write_text('"""Doc only."""\n')
    (tmp_path / "src" / "rco" / "core" / "lonely.py").write_text("X = 1\n")
    me = sys.modules[__name__]
    monkeypatch.setattr(me, "SRC", tmp_path / "src" / "rco")
    monkeypatch.setattr(me, "TESTS", tmp_path / "tests")
    monkeypatch.setattr(me, "MIRRORED", ("core",))
    monkeypatch.setattr(me, "TOP_LEVEL", ())
    assert _modules() == ["core/lonely.py"] and _tests_for("core/lonely.py") == []
