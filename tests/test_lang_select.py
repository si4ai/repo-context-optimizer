"""ci/lang_select.py: a change to one language selects no test of another (rules A, B, C)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci import lang_select as L  # noqa: E402

PKGS = set(L.packages(ROOT))
ALL_TESTS = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "tests").rglob("test_*.py"))


def _no_fps():
    raise AssertionError("an owned change must not need the scanner fingerprint")


def _kept(changed, fps=_no_fps):
    pl = L.plan(changed, ROOT, lambda p: (ROOT / p).read_text(encoding="utf-8"), fps)
    return pl, L.apply(pl, ALL_TESTS, PKGS)


def test_known_reach_is_the_real_cross_language_reach():
    """A new import of one language package by another makes this fail: an edit to the
    imported one would then select the importer's tests. Add it to KNOWN_REACH with why."""
    real = {k: sorted(v) for k, v in L.cross_reach(ROOT).items()}
    assert real == {k: sorted(v) for k, v in L.KNOWN_REACH.items()}


@pytest.mark.parametrize("pkg", sorted(PKGS))
def test_one_language_edit_selects_no_other_language(pkg):
    """Rule C: a synthetic edit to each of a package's own files, given every test in the
    repo as rco's answer, keeps no test owned by a language that does not reach it."""
    allowed = {pkg} | {q for q, deps in L.KNOWN_REACH.items() if pkg in deps}
    files = sorted(str(f.relative_to(ROOT)).replace("\\", "/") for f in (ROOT / L.LANG / pkg).rglob("*.py"))
    assert files
    for f in files:
        if L.is_lex_file(f):
            continue
        _, kept = _kept([f])
        owners = {L.test_owner(t, PKGS) for t in kept} - {""}
        assert owners <= allowed, (f, sorted(owners - allowed))
        assert pkg in owners or not any(L.test_owner(t, PKGS) == pkg for t in ALL_TESTS)
    tests_dir = ROOT / "tests" / "lang" / pkg
    if tests_dir.is_dir():
        _, kept = _kept([f"tests/lang/{pkg}/test_synthetic.py"])
        assert {L.test_owner(t, PKGS) for t in kept} - {""} <= {pkg}


def test_a_lex_file_keeps_its_owner_and_the_changed_fingerprints():
    pl, kept = _kept([L.LANG + "kotlin/lex.py"], fps=lambda: {"swift"})  # no lex.py exists yet
    assert pl.keep == {"kotlin", "swift"} and pl.engine and pl.neutral
    owners = {L.test_owner(t, PKGS) for t in kept} - {""}
    assert owners <= {"kotlin", "swift"}


def test_change_outside_the_language_tree_is_not_narrowed():
    pl, kept = _kept(["src/rco/core/build.py", "src/rco/lang/kotlin/extract.py"])
    assert not pl.narrow and kept == ALL_TESTS


def test_shared_lang_module_keeps_only_its_importers():
    pl, kept = _kept(["src/rco/lang/jvm.py"])
    assert {"java", "kotlin"} <= pl.keep
    assert "go" not in pl.keep and "rust" not in pl.keep


def test_engine_scanner_edit_is_a_lexer_change_and_a_helper_edit_is_not():
    text = (ROOT / L.ENGINE).read_text(encoding="utf-8")
    scanner = text.replace("d = max(0, d - 1)", "d = d - 1 if d > 0 else 0")
    helper = text.replace("def norm(s: str, limit: int = SIG_MAX) -> str:\n",
                          "def norm(s: str, limit: int = SIG_MAX) -> str:\n    limit = int(limit)\n")
    assert scanner != text and helper != text
    assert L.engine_lexer_only(text, scanner)
    assert not L.engine_lexer_only(text, helper)


def test_scanner_edit_with_no_output_change_keeps_only_engine_tests():
    pl, kept = _kept([L.ENGINE], fps=lambda: set())
    # base == head here: no unit changed, so it is all the scanner's
    assert pl.narrow and pl.engine and pl.keep == set() and not pl.neutral
    assert kept and set(kept) <= set(L.ENGINE_TESTS)


def test_fingerprint_failure_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "unpack", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no git")))
    mode, tests, reason = L.narrow(["tests/lang/go/test_extract.py"], [L.ENGINE], ROOT, "a", "b")
    assert mode == "all" and tests == [] and "failed" in reason


def _src_copy(tmp_path: Path, old: str = "", new: str = "") -> Path:
    dst = tmp_path / "src"
    shutil.copytree(ROOT / "src" / "rco", dst / "rco", ignore=shutil.ignore_patterns("__pycache__"))
    if old:
        f = dst / "rco" / "lang" / "engine.py"
        text = f.read_text(encoding="utf-8")
        assert old in text
        f.write_text(text.replace(old, new), encoding="utf-8")
    return dst


def test_fingerprint_names_only_the_language_whose_output_changed(tmp_path):
    """Rule B: blanking one more char of every Kotlin string body changes the Kotlin
    fingerprint (and the neutral fixtures, scanned in every mode), no other package's."""
    base = _src_copy(tmp_path / "b")
    old = "            _blank(code, i + body, max(i + body, end - body))"
    head = tmp_path / "head"
    _src_copy(head, old, old.replace("i + body", "i + body + 1"))
    shutil.copytree(ROOT / "tests", head / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    assert L.diff_fingerprints(head, base, tmp_path) == {"kotlin", L.NEUTRAL}


def test_fingerprint_unchanged_by_a_refactor(tmp_path):
    base = _src_copy(tmp_path / "b")
    head = tmp_path / "head"
    _src_copy(head, "d = max(0, d - 1)", "d = d - 1 if d > 0 else 0")
    shutil.copytree(ROOT / "tests", head / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    assert L.diff_fingerprints(head, base, tmp_path) == set()
