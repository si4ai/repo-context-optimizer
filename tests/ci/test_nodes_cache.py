"""The cut of a Python file is kept per machine by its bytes (card 1373): same answer, cut once."""
import pytest

from rco.ci import nodes
from rco.ci.affected import affected
from rco.core import fixture, memo
from rco.store.facts import scope as facts_scope

SRC = b'''import os
from lib import helper


class Box:
    """A box."""

    def grow(self):
        return helper(self.size)


def add(a, b):
    """Add."""
    return a + b


LIMIT = 3
'''


def _count_cuts(monkeypatch):
    calls: list[int] = []
    real = nodes._parse

    def counted(text, roots=None):
        calls.append(1)
        return real(text, roots)

    from rco.ci.nodes import parser as nodes_parser
    monkeypatch.setattr(nodes_parser, "_parse", counted)
    return calls


def test_a_cached_cut_equals_a_fresh_one(tmp_path):
    roots = frozenset({"lib"})
    fresh = nodes._parse(SRC, roots)
    with facts_scope(), memo.scope():
        first = nodes.parse(SRC, roots)
    with facts_scope(), memo.scope():
        second = nodes.parse(SRC, roots)
    assert first == fresh == second and fresh is not None


def test_a_file_is_cut_once_across_runs(monkeypatch):
    calls = _count_cuts(monkeypatch)
    with facts_scope(), memo.scope():
        nodes.parse(SRC, frozenset({"lib"}))
        nodes.parse(SRC, frozenset({"lib"}))
    with facts_scope(), memo.scope():
        nodes.parse(SRC, frozenset({"lib"}))
    assert len(calls) == 1


def test_the_roots_are_part_of_the_key(monkeypatch):
    calls = _count_cuts(monkeypatch)
    src = b"import json\n\n\ndef f():\n    return json.loads('1')\n"
    with facts_scope(), memo.scope():
        a = nodes.parse(src, frozenset({"lib"}))
        b = nodes.parse(src, None)
    assert len(calls) == 2
    assert a != b


def test_a_file_that_does_not_parse_stays_none(monkeypatch):
    calls = _count_cuts(monkeypatch)
    for _ in range(2):
        with facts_scope(), memo.scope():
            assert nodes.parse(b"def (:\n", None) is None
    assert len(calls) == 1


def test_a_changed_body_still_changes_the_cut():
    other = SRC.replace(b"return a + b", b"return b + a")
    with facts_scope(), memo.scope():
        a, b = nodes.parse(SRC), nodes.parse(other)
        c = nodes.change(SRC, other)
    assert a.units["def:add"].dump != b.units["def:add"].dump
    assert a.units["def:Box.grow"].dump == b.units["def:Box.grow"].dump
    assert "add" in c.names


@pytest.mark.parametrize("warm", [False, True])
def test_tests_select_the_same_nodes_cold_and_warm(tmp_path, warm):
    repo, base = fixture.make_repo(tmp_path / "r", {
        "lib.py": "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n",
        "tests/test_lib.py": "from lib import add, mul\n\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\n"
                             "def test_mul():\n    assert mul(2, 3) == 6\n",
    })
    head = fixture.commit(repo, {"lib.py": "def add(a, b):\n    return b + a\n\n\ndef mul(a, b):\n    return a * b\n"})
    if warm:
        affected(repo, base, head)
    got = affected(repo, base, head)
    assert got.nodes == ("tests/test_lib.py::test_add",)
