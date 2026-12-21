"""tests/ mirrors src/rco: every module of a moved package has its tests (card 1372).

The rule: src/rco/<dir>/<name>.py is tested in tests/<dir>/test_<name>.py.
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

MIRRORED = ("ci", "commands", "core", "lang", "measure")  # packages under src/rco whose modules must have tests
TOP_LEVEL = ("cli.py", "extract.py", "init.py", "mcp.py", "notice_heads.py", "notice_report.py",
             "registry.py")  # modules directly under src/rco, tested in tests/test_<name>.py
UNMIRRORED: dict[str, str] = {  # directly under src/rco and not mirrored, and why
    "__init__.py": "the version string only",
    "__main__.py": "two lines that call cli.main; tests/test_wheel_smoke.py runs it",
    "prose": "not moved by card 1372; tested in tests/test_prose_*.py",
    "store": "not moved by card 1372; tested in tests/test_store_sqlite.py",
}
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


def _sibling_stems(rel: str) -> set[str]:
    d = SRC / Path(rel).parent
    mine = _stem(rel)
    out: set[str] = set()
    for p in d.glob("*.py"):
        s = "language" if p.name == "__init__.py" else p.stem
        if s != mine:
            out.add(s)
    return out


def _required(rel: str) -> Path:
    return TESTS / Path(rel).parent / f"test_{_stem(rel)}.py"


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
    return sorted(found)


def test_every_mirrored_module_has_its_tests_or_a_documented_exemption():
    missing = [f"{m} -> {_required(m).relative_to(TESTS.parent).as_posix()}" for m in _modules()
               if m not in EXEMPT and not _required(m).is_file()]
    assert not missing, "add the test file or an EXEMPT entry with the reason:\n" + "\n".join(missing)


def test_the_mirrored_set_is_pinned_and_covers_all_of_src_rco():
    assert MIRRORED == ("ci", "commands", "core", "lang", "measure")
    assert TOP_LEVEL == ("cli.py", "extract.py", "init.py", "mcp.py", "notice_heads.py", "notice_report.py",
                         "registry.py")
    here = {p.name for p in SRC.iterdir()
            if p.suffix == ".py" or (p.is_dir() and (p / "__init__.py").is_file())}
    listed = set(MIRRORED) | set(TOP_LEVEL) | set(UNMIRRORED)
    assert here == listed, f"new: {sorted(here - listed)}; gone: {sorted(listed - here)}"
    assert all(why.strip() for why in UNMIRRORED.values())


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


def test_a_topic_file_does_not_stand_in_for_the_module_test(tmp_path, monkeypatch):
    # deleting tests/measure/test_replay.py while test_replay_accounting.py stays must fail (M7)
    src = tmp_path / "src" / "rco" / "measure"
    tests = tmp_path / "tests" / "measure"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "__init__.py").write_text('"""Doc only."""\n')
    (src / "replay.py").write_text("X = 1\n")
    (tests / "__init__.py").write_text("")
    (tests / "test_replay_accounting.py").write_text("def test_ok():\n    assert True\n")
    me = sys.modules[__name__]
    monkeypatch.setattr(me, "SRC", tmp_path / "src" / "rco")
    monkeypatch.setattr(me, "TESTS", tmp_path / "tests")
    monkeypatch.setattr(me, "MIRRORED", ("measure",))
    monkeypatch.setattr(me, "TOP_LEVEL", ())
    assert [t.name for t in _tests_for("measure/replay.py")] == ["test_replay_accounting.py"]
    with pytest.raises(AssertionError):
        test_every_mirrored_module_has_its_tests_or_a_documented_exemption()
    (tests / "test_replay.py").write_text("def test_ok():\n    assert True\n")
    test_every_mirrored_module_has_its_tests_or_a_documented_exemption()


def test_src_path_strings_in_tests_name_files_that_exist():
    # a test that names src/rco/...py must still point at a file (#120 D1)
    missing: list[str] = []
    for p in sorted(TESTS.rglob("*.py")):
        if "fixtures" in p.parts or "golden" in p.parts:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)):
                continue
            s = n.value
            if not s.startswith("src/rco/") or not s.endswith(".py"):
                continue
            if "<" in s or "__pycache__" in s or s.endswith(".bak"):
                continue
            if not (ROOT / s).is_file():
                missing.append(f"{p.relative_to(ROOT)}:{n.lineno}: {s}")
    assert not missing, "path no longer exists; update the test:\n" + "\n".join(missing)
