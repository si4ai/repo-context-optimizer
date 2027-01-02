"""bypass scan: unmapped writes to declared state stores, allowlist reasons and stale entries."""
from __future__ import annotations

from pathlib import Path

from rco.conform import bypass
from rco.conform import manifest as mf

ENTRY = '''def claim(cn):
    cn.execute("UPDATE jobs SET state = 'running' WHERE id = 1")
'''
BYPASS = '''def sneak(cn):
    cn.execute("DELETE FROM jobs WHERE id = 2")


def documented():
    """UPDATE jobs SET state = 'x'"""
'''
SQL = """CREATE PROCEDURE jobs_claim(IN p INT)
BEGIN
  UPDATE jobs SET state = 'running' WHERE id = p;
END //
CREATE PROCEDURE sneaky(IN p INT)
BEGIN
  UPDATE jobs j JOIN other o ON o.id = j.id SET j.state = 'done' WHERE o.id = p;
END //
"""


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "db").mkdir()
    (repo / "src" / "jobs.py").write_text(ENTRY, encoding="utf-8")
    (repo / "src" / "sneak.py").write_text(BYPASS, encoding="utf-8")
    (repo / "db" / "jobs.sql").write_text(SQL, encoding="utf-8")
    return repo


def _decl(allow: str = "") -> mf.ProtocolDecl:
    text = f'''
[protocol.jobs]
mode = "shadow"
state_stores = ["jobs"]

[[protocol.jobs.transitions]]
id = "claim"
from = "queued"
to = "running"
operation = "claim"
anchors = ["src/jobs.py:claim", "db/jobs.sql:jobs_claim"]
{allow}
'''
    decl = mf.loads(text).protocol("jobs")
    assert decl is not None
    return decl


def _items(findings) -> list[tuple[str, str, str]]:
    return [(f.where, f.item, f.actual) for f in findings]


def test_unmapped_writes_are_caught_and_docstrings_are_not(tmp_path):
    repo = _repo(tmp_path)
    found = _items(bypass.check_bypass(repo, _decl()))
    assert ("bypass", "src/sneak.py:2 sneak", "unmapped write") in found
    assert ("bypass", "db/jobs.sql:7 sneaky", "unmapped write") in found
    assert len(found) == 2


def test_allowlist_with_reason_excuses_a_write_and_stale_entries_fail(tmp_path):
    repo = _repo(tmp_path)
    allow = '''
[[protocol.jobs.bypass_allowlist]]
path = "src/sneak.py::sneak"
reason = "cleanup of deleted rows"

[[protocol.jobs.bypass_allowlist]]
path = "db/jobs.sql::sneaky"
reason = "repair procedure"
'''
    assert bypass.check_bypass(repo, _decl(allow)) == []
    stale = allow + '''
[[protocol.jobs.bypass_allowlist]]
path = "src/gone.py"
reason = "no longer writes"
'''
    assert ("allowlist", "src/gone.py", "stale") in _items(bypass.check_bypass(repo, _decl(stale)))


def test_allowlist_entry_needs_a_reason(tmp_path):
    import pytest
    with pytest.raises(mf.ManifestError):
        _decl('\n[[protocol.jobs.bypass_allowlist]]\npath = "src/sneak.py"\n')


def test_scan_lists_every_write(tmp_path):
    repo = _repo(tmp_path)
    writes = bypass.scan(repo, _decl())
    assert sorted((w.path, w.symbol) for w in writes) == [
        ("db/jobs.sql", "jobs_claim"), ("db/jobs.sql", "sneaky"),
        ("src/jobs.py", "claim"), ("src/sneak.py", "sneak")]
    assert "src/jobs.py" in bypass.repo_files(repo)


def test_docs_directory_is_excluded_from_bypass_scan(tmp_path):
    repo = _repo(tmp_path)
    (repo / "docs" / "examples").mkdir(parents=True)
    (repo / "docs" / "examples" / "copy.sql").write_text(
        "CREATE PROCEDURE doc_copy() BEGIN UPDATE jobs SET state = 'done'; END;\n",
        encoding="utf-8",
    )
    writes = bypass.scan(repo, _decl())
    assert all(not w.path.startswith("docs/") for w in writes)
