"""The map's JSON form of Trees and Nodes: shorter keys, nothing lost (schema rco.agentmap/2)."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from rco.core import build, fixture, mapjson, canon
from rco.core.forest_model import Prose, ProseSource, pack_from_obj, pack_to_obj
from rco.core.model import Kind, Node, Tree
from rco.core.pack import map_json, pack

HERE = Path(__file__).resolve().parents[1]
EXTS = (("python", "3"), ("sql", "3"))


def _n(name, module="", lines=(None, None), children=(), kind=Kind.FUNCTION):
    return Node(kind, name, module=module, line_begin=lines[0], line_end=lines[1], children=children)


def test_lines_are_one_pair():
    o = mapjson.node_to_obj(_n("f", "m", (3, 9)))
    assert o["lines"] == [3, 9] and "line_begin" not in o and "line_end" not in o
    assert "lines" not in mapjson.node_to_obj(_n("g", "m"))
    assert mapjson.node_to_obj(_n("h", "m", (4, None)))["lines"] == [4, None]


def test_module_is_left_out_when_the_parent_has_it():
    kid = _n("kid", "a.b", (2, 3))
    top = _n("top", "a.b", (1, 4), (kid,), Kind.CLASS)
    o = mapjson.node_to_obj(top)
    assert o["module"] == "a.b" and "module" not in o["children"][0]
    # a top node that has its Tree's module leaves it out too
    assert "module" not in mapjson.node_to_obj(top, "a.b")


def test_a_different_module_stays_and_an_empty_one_under_a_module_is_written():
    kid = _n("kid", "other")
    bare = _n("bare", "")
    top = _n("top", "a.b", children=(kid, bare), kind=Kind.CLASS)
    kids = mapjson.node_to_obj(top)["children"]
    assert kids[0]["module"] == "other" and kids[1]["module"] == ""
    assert mapjson.node_from_obj(mapjson.node_to_obj(top)) == top


@pytest.mark.parametrize("parent", ["", "a.b"])
def test_node_round_trip(parent):
    kid = _n("kid", "a.b", (2, 3))
    top = replace(_n("top", "a.b", (1, 4), (kid,), Kind.CLASS), sig="(x)", doc="d", path="p.py",
                  attrs=(("k", "v"),))
    assert mapjson.node_from_obj(mapjson.node_to_obj(top, parent), parent) == top


def test_tree_writes_extractors_only_when_they_differ():
    t = Tree("m", "sha256:aa", EXTS, (_n("f", "m"),))
    o = mapjson.tree_to_obj(t, EXTS)
    assert o == {"module": "m", "hash": "sha256:aa", "nodes": [{"kind": "function", "name": "f"}]}
    other = replace(t, extractors=(("go", "2"),))
    assert mapjson.tree_to_obj(other, EXTS)["extractors"] == [["go", "2"]]
    assert mapjson.tree_from_obj(mapjson.tree_to_obj(t, EXTS), EXTS) == t
    assert mapjson.tree_from_obj(mapjson.tree_to_obj(other, EXTS), EXTS) == other


@pytest.mark.parametrize("o", [{"kind": "function", "name": "f", "line_begin": 1},
                               {"kind": "function", "name": "f", "lines": [1]},
                               {"kind": "function", "name": "f", "lines": [0, 2]},
                               {"kind": "function", "name": "f", "lines": [True, 2]}])
def test_the_old_keys_and_bad_lines_are_refused(o):
    with pytest.raises(ValueError):
        mapjson.node_from_obj(o)


def test_the_old_tree_keys_are_refused():
    with pytest.raises(ValueError, match="unknown keys"):
        mapjson.tree_from_obj({"module": "m", "module_hash": "x", "nodes": []}, EXTS)


def _repo(tmp_path):
    files = {p.relative_to(HERE / "fixtures" / "forest_basic").as_posix(): p.read_bytes()
             for p in sorted((HERE / "fixtures" / "forest_basic").rglob("*")) if p.is_file()}
    return fixture.make_repo(tmp_path / "r", files)


def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _keys(v)


def test_the_map_has_no_old_key_and_writes_extractors_once(tmp_path):
    repo, sha = _repo(tmp_path)
    obj = json.loads(map_json(pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False)))
    keys = set(_keys(obj))
    assert not keys & {"line_begin", "line_end", "tree_hash", "module_hash"}
    assert {"lines", "hash"} <= keys
    assert obj["schema"] == "rco.agentmap/2" and obj["extractors"]
    assert all("extractors" not in t for t in obj["trees"])
    assert all("hash" in e for e in obj["forest"])


def test_every_tree_node_module_is_recovered_from_the_map(tmp_path):
    repo, sha = _repo(tmp_path)
    m = build.build_map(repo, sha)
    p = pack(repo, sha)
    back = pack_from_obj(json.loads(map_json(p)))
    assert [canon.tree_to_obj(t) for t in back.trees] == [canon.tree_to_obj(t) for t in m.trees]
    assert back == p


def test_prose_hash_round_trips_in_the_forest(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha)
    e = replace(p.forest[0], prose=Prose("text", ProseSource.MINED, p.forest[0].tree_hash))
    p2 = replace(p, forest=(e, *p.forest[1:]))
    obj = pack_to_obj(p2)
    assert obj["forest"][0]["hash"] == e.tree_hash and obj["forest"][0]["prose"]["hash"] == e.tree_hash
    assert "tree_hash" not in obj["forest"][0] and "tree_hash" not in obj["forest"][0]["prose"]
    assert pack_from_obj(json.loads(json.dumps(obj))) == p2


def test_a_map_of_the_old_schema_is_refused(tmp_path):
    repo, sha = _repo(tmp_path)
    obj = pack_to_obj(pack(repo, sha))
    obj["schema"] = "rco.agentmap/1"
    with pytest.raises(ValueError, match="schema must be rco.agentmap/2"):
        pack_from_obj(obj)
