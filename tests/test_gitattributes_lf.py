"""The repo pins LF checkout so goldens stay stable on Windows."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gitattributes_pins_lf():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in text


def test_fixtures_and_goldens_are_lf():
    raw = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z", "tests/fixtures", "tests/golden"]
    )
    paths = [p.decode() for p in raw.split(b"\0") if p]
    assert paths, "expected tracked fixtures or goldens"
    for rel in paths:
        data = (ROOT / rel).read_bytes()
        assert b"\r" not in data, rel


def test_gitattributes_only_change_selects_pytest():
    """Card 1361: a PR that changes only .gitattributes still runs this file."""
    import sys
    sys.path.insert(0, str(ROOT))
    from ci.test_select import load_map, select_jobs

    rules, jobs = load_map(ROOT / "ci" / "test-select.toml")
    assert "pytest" in jobs
    assert "pytest_windows" in jobs
    assert select_jobs([".gitattributes"], rules) == {"pytest", "pytest_windows"}
