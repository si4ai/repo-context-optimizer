"""PythonAstAdapter: anchors, state writes, enums, guards and normalized fingerprints."""
from __future__ import annotations

from pathlib import Path

from rco.conform.python_ast import PythonAstAdapter

SRC = '''"""module doc: UPDATE jobs SET state = 'x'"""
from enum import Enum


class JobState(Enum):
    queued = "queued"
    running = "running"


def claim(cn, state):
    """UPDATE jobs SET state = 'doc'"""
    if state == "queued":
        cn.execute("UPDATE jobs SET state = 'running' WHERE id = 1")
    return state


def elsewhere(cn):
    cn.execute("DELETE FROM jobs WHERE id = 2")
'''


def _write(tmp_path: Path, text: str, name: str = "jobs.py") -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_anchors_writes_enums_and_guards(tmp_path):
    a = PythonAstAdapter()
    anchors, writes, enums, guards = a.facts(_write(tmp_path, SRC), ("jobs",), ("queued", "running"))
    names = {x.symbol for x in anchors}
    assert {"JobState", "claim", "elsewhere"} <= names
    assert [(w.symbol, w.line) for w in writes] == [("claim", 13), ("elsewhere", 18)]
    assert sorted(m for m, _, _ in enums) == ["queued", "running"]
    assert [(g, s) for g, s, _ in guards] == [("queued", "claim")]
    assert "claim" in {x.symbol for x in a.anchors(_write(tmp_path, SRC, "b.py"))}
    assert len(a.state_writes(_write(tmp_path, SRC, "c.py"), ("jobs",))) == 2


def test_fingerprint_ignores_formatting_comments_and_docstrings(tmp_path):
    a = PythonAstAdapter()
    base = a.fingerprint(_write(tmp_path, SRC))
    noisy = SRC.replace('"""module doc: UPDATE jobs SET state = \'x\'"""', '"""other module doc"""') \
        .replace('    """UPDATE jobs SET state = \'doc\'"""\n', "    # a comment\n") \
        .replace("if state == \"queued\":", "if (state ==\n            'queued'):")
    assert noisy != SRC
    assert a.fingerprint(_write(tmp_path, noisy, "n.py")) == base
    logic = SRC.replace("'running' WHERE", "'done' WHERE")
    assert logic != SRC
    assert a.fingerprint(_write(tmp_path, logic, "l2.py")) != base


def test_syntax_error_has_no_facts(tmp_path):
    a = PythonAstAdapter()
    p = _write(tmp_path, "def (:\n", "bad.py")
    assert a.anchors(p) == [] and a.state_writes(p, ("jobs",)) == []
    assert len(a.fingerprint(p)) == 64
