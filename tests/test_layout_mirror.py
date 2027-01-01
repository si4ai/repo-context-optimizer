"""tests/ mirrors src/rco: every module of a moved package has its tests (card 1372).

The rule: src/rco/<dir>/<name>.py (or a split module package src/rco/<dir>/<name>/)
is tested in tests/<dir>/test_<name>.py, or, for a split module package, in
tests/<dir>/<name>/test_<topic>.py (card 1619).
More tests may sit in tests/<dir>/test_<name>_<topic>.py, but a topic file
never stands in for test_<name>.py, and it does not count for a shorter
stem when that full name is itself a module in the same package
(test_forest_model.py covers forest_model.py, not forest.py). A language package's __init__.py is tested in tests/<dir>/test_language.py
when it holds the LANGUAGE spec; an __init__.py that holds only a docstring
needs no test (the spec lives in rco.registry). Every package and module directly under src/rco is in
MIRRORED or TOP_LEVEL, or in UNMIRRORED with the reason. EXEMPT names a
module with no tests of its own, and why.
"""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "rco"
TESTS = ROOT / "tests"

MIRRORED = ("ci", "commands", "concepts", "conform", "core", "lang", "measure", "models")  # packages under src/rco whose modules must have tests
TOP_LEVEL = ("cli.py", "extract.py", "init", "mcp.py", "notice_heads.py", "notice_report.py",
             "registry")  # modules/packages directly under src/rco, tested in tests/test_<name>.py
UNMIRRORED: dict[str, str] = {  # directly under src/rco and not mirrored, and why
    "__init__.py": "the version string only",
    "__main__.py": "two lines that call cli.main; tests/test_wheel_smoke.py runs it",
    "prose": "not moved by card 1372; tested in tests/test_prose_*.py",
    "store": "not moved by card 1372; tested in tests/test_store_sqlite.py",
}
EXEMPT: dict[str, str] = {
    "concepts/__init__.py": "package re-exports only; covered by tests/concepts/test_*.py",
}  # "pkg/module.py": "why it has no test file of its own"


def _docstring_only(path: Path) -> bool:
    body = ast.parse(path.read_text(encoding="utf-8")).body
    return all(isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) for n in body)


def _modules() -> list[str]:
    out = list(TOP_LEVEL)
    for pkg in MIRRORED:
        pkg_dir = SRC / pkg
        if pkg == "lang":
            # a split module package under a language (lang/<language>/<name>/) is one module,
            # tested in tests/lang/<language>/test_<name>.py like a split package under core/
            for p in sorted(pkg_dir.rglob("*.py")):
                inner = p.relative_to(pkg_dir).parts
                if len(inner) > 2 and (pkg_dir / inner[0] / inner[1] / "__init__.py").is_file():
                    pkg_rel = (pkg_dir / inner[0] / inner[1]).relative_to(SRC).as_posix()
                    if pkg_rel not in out:
                        out.append(pkg_rel)
                    continue
                out.append(p.relative_to(SRC).as_posix())
            continue
        for p in sorted(pkg_dir.iterdir()):
            if p.suffix == ".py":
                out.append(p.relative_to(SRC).as_posix())
            elif p.is_dir() and (p / "__init__.py").is_file():
                out.append(p.relative_to(SRC).as_posix())
    return [m for m in out if not (m.endswith("__init__.py") and _docstring_only(SRC / m))]


def _stem(rel: str) -> str:
    p = Path(rel)
    return "language" if p.name == "__init__.py" else p.stem


def _sibling_stems(rel: str) -> set[str]:
    d = SRC / Path(rel).parent
    mine = _stem(rel)
    out: set[str] = set()
    for p in d.iterdir():
        if p.suffix == ".py":
            s = "language" if p.name == "__init__.py" else p.stem
        elif p.is_dir() and (p / "__init__.py").is_file():
            s = p.name
        else:
            continue
        if s != mine:
            out.add(s)
    return out


def _required(rel: str) -> Path:
    return TESTS / Path(rel).parent / f"test_{_stem(rel)}.py"


def _test_package(rel: str) -> Path | None:
    """tests/<dir>/<name>/ for a split module package src/rco/<dir>/<name>/, else None."""
    if (SRC / rel).is_dir():
        return TESTS / rel
    return None


def _has_tests(rel: str) -> bool:
    if _required(rel).is_file():
        return True
    tp = _test_package(rel)
    return tp is not None and tp.is_dir() and any(tp.glob("test_*.py"))


def _tests_for(rel: str) -> list[Path]:
    d = TESTS / Path(rel).parent
    stem = _stem(rel)
    other = _sibling_stems(rel)
    found: list[Path] = []
    for t in d.glob("test_*.py"):
        if t.stem == f"test_{stem}":
            found.append(t)
            continue
        if t.stem.startswith(f"test_{stem}_") and t.stem[len("test_"):] not in other:
            found.append(t)
    tp = _test_package(rel)
    if tp is not None and tp.is_dir():
        found += list(tp.glob("test_*.py"))
    return sorted(found)


def test_every_mirrored_module_has_its_tests_or_a_documented_exemption():
    missing = [f"{m} -> {_required(m).relative_to(TESTS.parent).as_posix()}" for m in _modules()
               if m not in EXEMPT and not _has_tests(m)]
    assert not missing, "add the test file or an EXEMPT entry with the reason:\n" + "\n".join(missing)


def test_the_mirrored_set_is_pinned_and_covers_all_of_src_rco():
    assert MIRRORED == ("ci", "commands", "concepts", "conform", "core", "lang", "measure", "models")
    assert TOP_LEVEL == ("cli.py", "extract.py", "init", "mcp.py", "notice_heads.py", "notice_report.py",
                         "registry")
    here = {p.name for p in SRC.iterdir()
            if p.suffix == ".py" or (p.is_dir() and (p / "__init__.py").is_file())}
    listed = set(MIRRORED) | set(TOP_LEVEL) | set(UNMIRRORED)
    assert here == listed, f"new: {sorted(here - listed)}; gone: {sorted(listed - here)}"
    assert all(why.strip() for why in UNMIRRORED.values())


def test_exemptions_name_real_modules_with_a_reason():
    for m, why in EXEMPT.items():
        assert ((SRC / m).is_file() or (SRC / m / "__init__.py").is_file()) and why.strip(), m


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


def test_a_longer_module_stem_does_not_cover_the_shorter_one(tmp_path, monkeypatch):
    # deleting tests/core/test_forest.py must fail: test_forest_model.py is
    # forest_model.py's test, not a topic test of forest.py (#120 W1)
    src = tmp_path / "src" / "rco" / "core"
    tests = tmp_path / "tests" / "core"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "__init__.py").write_text('"""Doc only."""\n')
    (src / "forest.py").write_text("X = 1\n")
    (src / "forest_model.py").write_text("Y = 1\n")
    (tests / "__init__.py").write_text("")
    (tests / "test_forest_model.py").write_text("def test_ok():\n    assert True\n")
    me = sys.modules[__name__]
    monkeypatch.setattr(me, "SRC", tmp_path / "src" / "rco")
    monkeypatch.setattr(me, "TESTS", tmp_path / "tests")
    monkeypatch.setattr(me, "MIRRORED", ("core",))
    monkeypatch.setattr(me, "TOP_LEVEL", ())
    assert [t.name for t in _tests_for("core/forest.py")] == []
    assert [t.name for t in _tests_for("core/forest_model.py")] == ["test_forest_model.py"]
    with pytest.raises(AssertionError):
        test_every_mirrored_module_has_its_tests_or_a_documented_exemption()


def test_a_split_module_package_still_requires_its_test_file(tmp_path, monkeypatch):
    pkg = tmp_path / "src" / "rco" / "core" / "bundle"
    pkg.mkdir(parents=True)
    (tmp_path / "src" / "rco" / "core" / "__init__.py").write_text('"""Doc only."""\n')
    (pkg / "__init__.py").write_text("from rco.core.bundle.part import X\n")
    (pkg / "part.py").write_text("X = 1\n")
    me = sys.modules[__name__]
    monkeypatch.setattr(me, "SRC", tmp_path / "src" / "rco")
    monkeypatch.setattr(me, "TESTS", tmp_path / "tests")
    monkeypatch.setattr(me, "MIRRORED", ("core",))
    monkeypatch.setattr(me, "TOP_LEVEL", ())
    assert _modules() == ["core/bundle"]
    with pytest.raises(AssertionError):
        test_every_mirrored_module_has_its_tests_or_a_documented_exemption()
