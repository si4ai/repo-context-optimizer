"""Every shipped language with test selection has a selection fixture with zero misses (card 1425).

The shipped list is the language table (moved from README.md to docs/languages.md): each row whose `rco tests`
column describes test files or selection, not a row that starts with
"no test file pattern". Each such language needs
tests/fixtures/select/LANG/ (tools/select_truth.py says what is in one). Its
`failed` lists were measured by running the fixture's own tests with each
mutation applied (`python tools/select_truth.py measure LANG`); this test
asks `rco tests` for each mutation and fails on any failed test file the
selection leaves out.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_readme_languages import NAME  # noqa: E402
from tools import select_truth  # noqa: E402

LANGUAGES_DOC = ROOT / "docs" / "languages.md"


def _shipped() -> list[str]:
    rows = [ln.split("|") for ln in LANGUAGES_DOC.read_text(encoding="utf-8").splitlines()
            if ln.startswith("| ") and ln.count("|") == 6]
    out = []
    for lang, name in NAME.items():
        for r in rows:
            first = r[1].strip()
            tests = r[4].strip()
            if first == "Language" or tests.startswith("no test file pattern") or tests in ("none", "planned"):
                continue
            if first == name or first.startswith(name + " "):
                out.append(lang)
    return sorted(set(out))


def test_the_languages_doc_lists_the_selection_languages():
    assert {"python", "go", "js", "rust", "docker"} <= set(_shipped())


def test_every_shipped_selection_language_has_a_fixture():
    missing = [lang for lang in _shipped() if lang not in select_truth.languages()]
    assert not missing, f"add tests/fixtures/select/LANG for: {missing} (tools/select_truth.py)"


@pytest.mark.parametrize("lang", _shipped())
def test_the_fixture_is_measured(lang):
    t = select_truth.truth(lang)
    files = select_truth.files(lang)
    assert t["tests"] and set(t["tests"]) <= set(files)
    assert t["mutations"]
    for m in t["mutations"]:
        assert m["failed"], f"{lang} {m['file']}: no test failed; measure it or pick a mutation a test sees"
        assert set(m["failed"]) <= set(t["tests"])
        select_truth.mutate(files, m)  # the text to replace is there exactly once


@pytest.mark.parametrize("lang", _shipped())
def test_selection_has_zero_misses(lang, tmp_path):
    misses = [(r.file, r.misses) for r in select_truth.score(lang, tmp_path) if r.misses]
    assert misses == []
