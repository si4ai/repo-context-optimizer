"""Canonical JSON and hashes (rco.core.canon): sorted, compact, round-trips."""
import pytest

from rco.core import canon
from rco.core.model import Kind, Node, Tree


def test_canonical_json_is_sorted_compact_utf8_and_refuses_nan():
    assert canon.canonical_json({"b": 1, "a": "é"}) == '{"a":"é","b":1}'.encode()
    with pytest.raises(ValueError):
        canon.canonical_json({"x": float("nan")})
    assert canon.sha256_tag(b"").startswith("sha256:e3b0c442")


def test_a_tree_round_trips_and_its_hash_follows_its_content():
    t = Tree("m", "sha256:0", (("python", "1"),), (Node(Kind.PYMODULE, "m", path="m.py"),))
    obj = canon.tree_to_obj(t)
    assert canon.tree_from_obj(obj) == t
    other = Tree("m", "sha256:0", (("python", "1"),), (Node(Kind.PYMODULE, "n", path="m.py"),))
    assert canon.tree_hash(t) == canon.tree_hash(t) != canon.tree_hash(other)


def test_unknown_keys_are_refused():
    with pytest.raises(ValueError):
        canon.node_from_obj({"kind": "function", "name": "f", "extra": 1})


def test_line_ranges_round_trip_and_are_omitted_from_tree_hash():
    a = Node(Kind.FUNCTION, "f", sig="()", line_begin=1, line_end=2)
    b = Node(Kind.FUNCTION, "f", sig="()", line_begin=10, line_end=20)
    ta = Tree("m", "sha256:0", (("python", "2"),), (a,))
    tb = Tree("m", "sha256:0", (("python", "2"),), (b,))
    oa = canon.node_to_obj(a)
    assert oa["line_begin"] == 1 and oa["line_end"] == 2
    assert canon.node_from_obj(oa) == a
    assert canon.tree_hash(ta) == canon.tree_hash(tb)
    bare = Node(Kind.FUNCTION, "f", sig="()")
    assert canon.tree_hash(Tree("m", "sha256:0", (("python", "2"),), (bare,))) == canon.tree_hash(ta)


def test_module_round_trips_and_is_part_of_tree_hash():
    a = Node(Kind.FUNCTION, "f", sig="()", module="pkg.a")
    b = Node(Kind.FUNCTION, "f", sig="()", module="other")
    ta = Tree("m", "sha256:0", (("python", "3"),), (a,))
    tb = Tree("m", "sha256:0", (("python", "3"),), (b,))
    oa = canon.node_to_obj(a)
    assert oa["module"] == "pkg.a"
    assert canon.node_from_obj(oa) == a
    assert canon.tree_hash(ta) != canon.tree_hash(tb)
    bare = Node(Kind.FUNCTION, "f", sig="()")
    assert "module" not in canon.node_to_obj(bare)
    assert canon.tree_hash(Tree("m", "sha256:0", (("python", "3"),), (bare,))) != canon.tree_hash(ta)
