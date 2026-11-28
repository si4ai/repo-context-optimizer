"""tests/ mirrors src/rco: every module of a moved package has its test file (card 1372).

The rule: src/rco/<dir>/<name>.py is tested in tests/<dir>/test_<name>.py, and
a language package's __init__.py (its LANGUAGE spec) in
tests/<dir>/test_language.py. MIRRORED lists the packages moved so far; each
later step of card 1372 adds its own. EXEMPT names a module with no test file
of its own, and why.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "rco"
TESTS = ROOT / "tests"

MIRRORED = ("lang",)  # packages under src/rco whose modules must have a mirrored test
TOP_LEVEL = ("registry.py",)  # modules directly under src/rco moved by card 1372
EXEMPT = {
    "lang/__init__.py": "docstring only: names the packages, holds no code",
}


def _test_for(rel: str) -> str:
    p = Path(rel)
    name = "test_language.py" if p.name == "__init__.py" else f"test_{p.stem}.py"
    return (p.parent / name).as_posix()


def _modules() -> list[str]:
    out = [m for m in TOP_LEVEL]
    for pkg in MIRRORED:
        out += sorted(p.relative_to(SRC).as_posix() for p in (SRC / pkg).rglob("*.py"))
    return out


def test_every_mirrored_module_has_its_test_file_or_a_documented_exemption():
    missing = [f"{m} -> tests/{_test_for(m)}" for m in _modules()
               if m not in EXEMPT and not (TESTS / _test_for(m)).is_file()]
    assert not missing, "add the test file or an EXEMPT entry with the reason:\n" + "\n".join(missing)


def test_exemptions_name_real_modules_with_a_reason():
    for m, why in EXEMPT.items():
        assert (SRC / m).is_file() and why.strip(), m


def test_no_test_file_under_a_mirrored_package_points_at_a_missing_module():
    expected = {_test_for(m) for m in _modules()}
    for pkg in MIRRORED:
        for t in sorted((TESTS / pkg).rglob("test_*.py")):
            rel = t.relative_to(TESTS).as_posix()
            assert rel in expected, f"tests/{rel} mirrors no module under src/rco/{pkg}"


def test_mirrored_test_packages_import_without_basename_clashes():
    for pkg in MIRRORED:
        for d in sorted({p.parent for p in (TESTS / pkg).rglob("test_*.py")}):
            assert (d / "__init__.py").is_file(), f"{d.relative_to(ROOT)} needs __init__.py"
