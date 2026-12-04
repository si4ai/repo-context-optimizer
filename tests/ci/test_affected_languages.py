"""An edit to one language's extractor selects no other language's tests, beyond the
couplings listed here (each is a real import or registry use, not a name collision).

The direct set of `rco tests` (docs/guide/test-selection.md) did this with a
repo-specific rule before; now it is the name reach alone."""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

import pytest

from rco.ci.affected import affected
from rco.core import fixture

ROOT = Path(__file__).resolve().parents[2]
LANG = ROOT / "src" / "rco" / "lang"
PKGS = sorted(p.name for p in LANG.iterdir() if p.is_dir() and not p.name.startswith("_"))

# another language's tests that a change to the key's extractor may select, and why
KNOWN = {
    "kotlin": {"swift"},  # swift's tests build Kotlin sources (fixtures/select)
    "proto": {"stubs"},  # the stub index reads proto options
    "ruby": {"python"},  # the python CLI and routes tests load ruby files
}
# not sql: SqlExtractor is wired into rco.extract.EXTRACTORS, which every command that maps a
# repo uses, so a change to it really reaches every end-to-end test
CHECKED = ["cobol", "docker", "kotlin", "proto", "ruby"]


def _owner(path: str) -> str:
    m = re.match(r"tests/lang/([^/]+)/", path) or re.match(r"tests/test_registry_(\w+)\.py", path)
    return m.group(1) if m and m.group(1) in PKGS else ""


def _edited(text: str) -> str | None:
    """The file with every return value or-ed with None: a real change to what it returns."""
    tree = ast.parse(text)
    n = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            node.value = ast.BoolOp(ast.Or(), [ast.Constant(None), node.value])
            n += 1
    return ast.unparse(ast.fix_missing_locations(tree)) if n else None


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("iso")
    files = {}
    for top in ("src", "tests"):
        for p in (ROOT / top).rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                files[str(p.relative_to(ROOT)).replace("\\", "/")] = p.read_bytes()
    subprocess.run(["git", "init", "-q", str(tmp)], check=True)
    return tmp, fixture.commit(tmp, files)


@pytest.mark.parametrize("pkg", CHECKED)
def test_a_language_edit_selects_no_other_languages_tests(pkg, repo, monkeypatch, tmp_path):
    monkeypatch.setenv("RCO_WORKERS", "1")
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    tmp, base = repo
    f = f"src/rco/lang/{pkg}/extract.py"
    new = _edited((ROOT / f).read_text(encoding="utf-8"))
    assert new is not None
    head = fixture.commit(tmp, {f: new})
    try:
        got = affected(tmp, base, head)
    finally:
        fixture.git(tmp, "reset", "-q", "--hard", base)
    owners = {_owner(t) for t in got.tests} - {"", pkg}
    assert owners <= KNOWN.get(pkg, set()), (pkg, sorted(owners - KNOWN.get(pkg, set())))
    assert any(_owner(t) == pkg for t in got.tests), sorted(got.tests)  # its own tests run
    assert len(got.tests) < 60, len(got.tests)  # the whole suite is 200+ files
