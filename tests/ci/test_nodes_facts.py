"""Card 1592: a test file's per-node name uses are kept as JSON by blob id, and a pick from the
kept facts is the pick the base made from the file's text."""
from __future__ import annotations

import json

import pytest

from rco.ci.nodes import file_facts, pick_from_facts

TEXT = b'''import pkg
from pkg import util

def test_a():
    pkg.f()

def helper():
    pkg.g()

def test_b(fx):
    util.h()

class TestK:
    attr = pkg.cls_attr

    def test_m(self):
        pkg.m()

    def test_n(self, fx):
        pass

class Other(unittest.TestCase):
    def test_o(self):
        pkg.o()
'''
ROOTS = frozenset({"pkg"})


def _pick(text, tainted, cautious=True, fixtures=None, classes=(), through_json=True):
    facts = file_facts(text, ROOTS)
    if through_json:
        facts = json.loads(json.dumps(facts))
    why: dict[str, str] = {}
    return pick_from_facts("t.py", facts, set(tainted), fixtures, classes, why, cautious), why


# expected values are what the base's pick_tests returned on the same text
@pytest.mark.parametrize("tainted,fixtures,classes,nodes", [
    ({".f"}, None, (), ["t.py::test_a"]),
    ({"pkg:f"}, None, (), ["t.py::test_a"]),
    ({".h"}, None, (), ["t.py::test_b"]),
    ({".m"}, None, (), ["t.py::TestK::test_m"]),
    ({".test_n"}, None, (), ["t.py::TestK::test_n"]),
    ({".cls_attr"}, None, (), ["t.py::TestK"]),  # a class attribute reaches the whole class
    ({".o", "pkg:f"}, None, (), ["t.py::test_a", "t.py::Other::test_o"]),
    ({"fx"}, {"fx"}, (), ["t.py::test_b", "t.py::TestK::test_n"]),  # a fixture asked for by parameter
    ({"fx"}, None, (), []),
    ({".g"}, None, (), []),  # used only by a helper that is no test
    (set(), None, ("TestK",), ["t.py::TestK"]),
])
def test_a_pick_from_kept_facts_picks_what_the_text_picked(tainted, fixtures, classes, nodes):
    (picked, reason), _ = _pick(TEXT, tainted, fixtures=fixtures, classes=classes)
    assert (picked, reason) == (nodes, None)
    assert _pick(TEXT, tainted, fixtures=fixtures, classes=classes, through_json=False)[0] == (picked, reason)


def test_the_facts_do_not_depend_on_the_change_or_on_cautious():
    """One file's facts answer every tainted set and both modes: weak uses (a string or keyword) pick only when cautious."""
    text = b'import pkg\ndef test_a():\n    run("pkg_name", key=pkg_kw)\n'
    assert _pick(text, {"pkg_name"}, cautious=True)[0][0] == ["t.py::test_a"]
    assert _pick(text, {"pkg_name"}, cautious=False)[0][0] == []
    assert _pick(text, {"run"}, cautious=False)[0][0] == ["t.py::test_a"]


def test_a_whole_file_reason_is_told_from_the_facts_alone():
    assert _pick(b"import importlib\ndef test_a():\n    importlib.import_module(n)\n", {".x"})[0] == (
        ["t.py"], "imports by a computed name")
    assert _pick(b"import importlib\ndef test_a():\n    importlib.import_module(n)\n", {".x"}, cautious=False)[0] == ([], None)
    assert _pick(b'import pytest\n' + bytes([64]) + b'pytest.mark.parametrize("x", [1], indirect=True)\ndef test_a(x):\n    pass\n',
                 {".x"})[0] == (["t.py"], "parametrize indirect=")
    assert _pick(b"def test_a(:\n", {".x"})[0] == (["t.py"], "does not parse")
