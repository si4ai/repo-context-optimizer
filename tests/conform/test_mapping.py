"""static mapping: anchors, bidirectional enum/guard mapping, fingerprints and pairing."""
from __future__ import annotations

from pathlib import Path

from rco.conform import manifest as mf
from rco.conform import mapping

CODE = '''from enum import Enum


class JobState(Enum):
    queued = "queued"
    running = "running"


def claim(cn, state):
    if state == "queued":
        cn.execute("UPDATE jobs SET state = 'running'")


def finish(cn):
    cn.execute("UPDATE jobs SET state = 'done'")
'''

SQL = """CREATE PROCEDURE jobs_claim(IN p INT)
BEGIN
  IF (SELECT state FROM jobs WHERE id = p) = 'queued' THEN
    UPDATE jobs SET state = 'running' WHERE id = p;
  END IF;
END //
"""


def _decl(extra: str = "", code: str = '["src/jobs.py"]', mode: str = "enforced") -> mf.ProtocolDecl:
    text = f'''
[protocol.jobs]
mode = "{mode}"
backend = "spin"
model = "m.pml"
code = {code}
state_stores = ["jobs"]
states = ["queued", "running"]
concurrency_tests = ["tests/test_jobs_race.py"]
{extra}

[[protocol.jobs.transitions]]
id = "claim"
from = "queued"
to = "running"
operation = "claim"
anchors = ["{code[2:-2]}:{'jobs_claim' if code.endswith('.sql"]') else 'claim'}"]
'''
    m = mf.loads(text)
    decl = m.protocol("jobs")
    assert decl is not None
    return decl


def _repo(tmp_path: Path, code: str = CODE, name: str = "src/jobs.py") -> Path:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / name).write_text(code, encoding="utf-8")
    (repo / "tests" / "test_jobs_race.py").write_text("def test_race():\n    pass\n", encoding="utf-8")
    return repo


def _items(findings) -> list[tuple[str, str]]:
    return [(f.where, f.actual) for f in findings]


def test_clean_mapping_passes(tmp_path):
    repo = _repo(tmp_path)
    findings, _ = mapping.check_code(repo, _decl())
    assert findings == []


def test_missing_anchor_symbol_and_unanchored_transition(tmp_path):
    repo = _repo(tmp_path)
    decl = _decl()
    bad = mf.loads('''
[protocol.jobs]
mode = "enforced"
backend = "spin"
model = "m.pml"
code = ["src/jobs.py"]
concurrency_tests = ["tests/test_jobs_race.py"]

[[protocol.jobs.transitions]]
id = "claim"
from = "queued"
to = "running"
operation = "claim"
anchors = ["src/jobs.py:missing_fn", "src/gone.py:claim"]

[[protocol.jobs.transitions]]
id = "finish"
from = "running"
to = "done"
operation = "finish"
''').protocol("jobs")
    findings = mapping.check_anchors(repo, bad, mapping.collect(repo, bad))
    assert sorted(_items(findings)) == [("anchor", "missing"), ("anchor", "symbol not found"),
                                        ("transition", "no anchor")]
    assert decl.name == "jobs"


def test_unmapped_guard_and_unknown_enum_member_are_caught(tmp_path):
    repo = _repo(tmp_path, CODE.replace("def finish(cn):", "def finish(cn, state):\n    if state == 'running':\n        pass\n"))
    findings = mapping.check_mapping(repo, _decl(), mapping.collect(repo, _decl()))
    assert ("guard", "unmapped") in _items(findings)
    repo2 = _repo(tmp_path / "b", CODE.replace('running = "running"', 'running = "running"\n    paused = "paused"'))
    findings2 = mapping.check_mapping(repo2, _decl(), mapping.collect(repo2, _decl()))
    assert ("enum", "not in states") in _items(findings2)


def test_state_missing_from_code_is_caught(tmp_path):
    repo = _repo(tmp_path, "def claim(cn):\n    cn.execute(\"UPDATE jobs SET state = 1\")\n")
    decl = mf.loads('''
[protocol.jobs]
code = ["src/jobs.py"]
states = ["queued", "archived"]

[[protocol.jobs.transitions]]
id = "claim"
from = "queued"
to = "archived"
operation = "claim"
anchors = ["src/jobs.py:claim"]
''').protocol("jobs")
    findings = mapping.check_mapping(repo, decl, mapping.collect(repo, decl))
    assert ("state", "not found") in _items(findings)


def test_sql_mapping(tmp_path):
    repo = _repo(tmp_path, SQL, "src/jobs.sql")
    decl = _decl(code='["src/jobs.sql"]')
    findings, _ = mapping.check_code(repo, decl)
    assert findings == []


def test_fingerprint_formatting_is_quiet_and_logic_edit_is_drift(tmp_path):
    repo = _repo(tmp_path)
    decl = _decl()
    pinned = mapping.code_fingerprint(repo, decl)
    assert pinned.startswith("sha256:")
    text = f'fingerprint = "{pinned}"'
    (repo / "src" / "jobs.py").write_text(CODE.replace("if state == \"queued\":", "if  (state == 'queued'):") + "\n# trailing comment\n",
                                          encoding="utf-8")
    assert mapping.check_fingerprint(repo, _decl(text)) == []
    (repo / "src" / "jobs.py").write_text(CODE.replace("'running'", "'done'"), encoding="utf-8")
    drift = mapping.check_fingerprint(repo, _decl(text))
    assert _items(drift) and drift[0].where == "fingerprint"
    (repo / "src" / "jobs.sql").write_text(SQL, encoding="utf-8")
    sql_decl = _decl(code='["src/jobs.sql"]')
    sql_pin = mapping.code_fingerprint(repo, sql_decl)
    (repo / "src" / "jobs.sql").write_text(SQL.replace("UPDATE jobs SET", "update jobs\n  set"), encoding="utf-8")
    assert mapping.check_fingerprint(repo, _decl(f'fingerprint = "{sql_pin}"', code='["src/jobs.sql"]')) == []
    (repo / "src" / "jobs.sql").write_text(SQL.replace("'running'", "'done'"), encoding="utf-8")
    assert mapping.check_fingerprint(repo, _decl(f'fingerprint = "{sql_pin}"', code='["src/jobs.sql"]'))


def test_pairing_required_for_enforced_protocols(tmp_path):
    repo = _repo(tmp_path)
    no_pair = mf.loads('[protocol.jobs]\nmode = "enforced"\nbackend = "spin"\nmodel = "m.pml"\ncode = ["src/jobs.py"]\n').protocol("jobs")
    assert _items(mapping.check_pairing(repo, no_pair)) == [("pairing", "none declared")]
    missing = mf.loads('[protocol.jobs]\nmode = "enforced"\nbackend = "spin"\nmodel = "m.pml"\ncode = ["src/jobs.py"]\n'
                       'fault_tests = ["tests/test_crash.py"]\n').protocol("jobs")
    assert _items(mapping.check_pairing(repo, missing)) == [("pairing", "missing")]
    assert mapping.check_pairing(repo, _decl()) == []
    shadow = mf.loads('[protocol.jobs]\nmode = "shadow"\ncode = ["src/jobs.py"]\n').protocol("jobs")
    assert mapping.check_pairing(repo, shadow) == []


def test_missing_code_file(tmp_path):
    repo = _repo(tmp_path)
    (repo / "src" / "jobs.py").unlink()
    findings, _ = mapping.check_code(repo, _decl())
    assert ("code", "missing") in _items(findings)
