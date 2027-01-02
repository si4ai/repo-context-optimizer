"""SqlAdapter: routine anchors, state writes, enum members, guards and normalized fingerprints."""
from __future__ import annotations

from pathlib import Path

from rco.conform.sql import SqlAdapter, normalize

SRC = """CREATE TABLE jobs (id INT, state ENUM('queued','running','done'));
CREATE PROCEDURE jobs_claim(IN p INT)
BEGIN
  -- UPDATE jobs SET state = 'x'
  IF (SELECT state FROM jobs WHERE id = p) = 'queued' THEN
    UPDATE jobs SET state = 'running' WHERE id = p;
  END IF;
END //
CREATE PROCEDURE sneaky(IN p INT)
BEGIN
  DELETE FROM jobs WHERE id = p;
END //
"""


def _write(tmp_path: Path, text: str, name: str = "jobs.sql") -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_anchors_writes_enums_and_guards(tmp_path):
    a = SqlAdapter()
    anchors, writes, enums, guards = a.facts(_write(tmp_path, SRC), ("jobs",), ("queued", "running"))
    assert {x.symbol for x in anchors} == {"jobs", "jobs_claim", "sneaky"}
    assert sorted(w.symbol for w in writes) == ["jobs_claim", "sneaky"]
    assert sorted(m for m, _, _ in enums) == ["done", "queued", "running"]
    assert [(g, s) for g, s, _ in guards] == [("queued", "jobs_claim")]
    assert len(a.state_writes(_write(tmp_path, SRC, "b.sql"), ("jobs",))) == 2


def test_fingerprint_ignores_formatting_comments_and_keyword_case(tmp_path):
    a = SqlAdapter()
    base = a.fingerprint(_write(tmp_path, SRC))
    noisy = SRC.replace("    UPDATE jobs SET", "    update   jobs\n     set").replace("-- UPDATE jobs SET state = 'x'",
                                                                            "-- changed comment")
    assert noisy != SRC
    assert a.fingerprint(_write(tmp_path, noisy, "n.sql")) == base
    logic = SRC.replace("state = 'running'", "state = 'done'")
    assert a.fingerprint(_write(tmp_path, logic, "l.sql")) != base
    literal_case = SRC.replace("'running' WHERE", "'Running' WHERE")
    assert a.fingerprint(_write(tmp_path, literal_case, "c.sql")) != base
    assert normalize("SELECT 'A  B'") == "select 'A  B'"
