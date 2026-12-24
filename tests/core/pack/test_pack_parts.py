"""rco map --for holds the --for files' parts: their nodes, and what changed against a base (card 1390)."""
import json

from rco import cli
from rco.core import fixture, maplookup
from rco.core.forest_model import pack_from_obj, pack_to_obj
from rco.core.output import Exit
from rco.core.pack import map_json, pack, pack_markdown

BODY_MARK = "return x * 7919"
A = ("def run(x: int) -> int:\n    " + BODY_MARK + "\n\n\n"
     "def gone() -> None:\n    pass\n\n\n"
     "class Job:\n    def go(self) -> int:\n        return 1\n")
A2 = ("def run(x: int, y: int = 0) -> int:\n    " + BODY_MARK + "\n\n\n"
      "def fresh() -> None:\n    pass\n\n\n"
      "class Job:\n    def go(self) -> int:\n        return 2\n")
FILES = {"pkg/__init__.py": "", "pkg/a.py": A, "pkg/b.py": "from pkg.a import run\n\n\ndef main():\n    return run(1)\n"}


def _repo(tmp_path):
    return fixture.make_repo(tmp_path / "r", FILES)


def test_without_a_base_the_part_is_the_files_outline(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["pkg/a.py"], fit_to_imports=False)
    (part,) = p.parts
    assert part.path == "pkg/a.py" and part.base is None and part.changed is None
    names = {c.name for n in part.nodes for c in n.children}
    assert {"run", "gone", "Job"} <= names
    text = map_json(p).decode()
    assert BODY_MARK not in text  # the parts, not the file text
    obj = json.loads(text)
    assert obj["parts"][0]["changed"] is None and obj["parts"][0]["path"] == "pkg/a.py"


def test_a_worktree_edit_names_changed_new_and_removed_nodes(tmp_path):
    repo, sha = _repo(tmp_path)
    (repo / "pkg" / "a.py").write_text(A2)
    p = pack(repo, sha, ["pkg/a.py"], fit_to_imports=False)
    (part,) = p.parts
    assert part.base == sha  # a working-tree map compares with HEAD
    assert set(part.changed) == {("pkg.a", "run"), ("pkg.a", "fresh")}
    assert part.removed == (("pkg.a", "gone"),)
    # a body-only edit (Job.go) changes no node: nodes carry no body or lines
    assert ("pkg.a", "Job", "go") not in part.changed
    assert "fresh" in {c.name for n in part.nodes for c in n.children}


def test_replay_style_base_is_the_parent(tmp_path):
    repo, a = _repo(tmp_path)
    b = fixture.commit(repo, {"pkg/a.py": A2}, "edit")
    (part,) = pack(repo, b, ["pkg/a.py"], fit_to_imports=False, as_if_head=True, base=a).parts
    assert part.base == a and ("pkg.a", "run") in part.changed
    (plain,) = pack(repo, b, ["pkg/a.py"], fit_to_imports=False).parts
    assert plain.changed is None  # a clean map at HEAD has no base


def test_parts_round_trip_and_markdown_is_the_same_object(tmp_path):
    repo, sha = _repo(tmp_path)
    (repo / "pkg" / "a.py").write_text(A2)
    p = pack(repo, sha, ["pkg/a.py"], fit_to_imports=False)
    assert pack_from_obj(pack_to_obj(p)) == p
    md = pack_markdown(p, "pkg/a.py")
    assert "## Own files" in md and "### pkg/a.py  (against " in md
    assert "changed pkg.a.fresh, pkg.a.run" in md and "removed pkg.a.gone" in md


def test_lookups_reach_the_for_files_own_nodes(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    assert cli.main(["map", "--repo", str(repo), "--for", "pkg/a.py", "--get", "gone"]) == Exit.OK
    got = json.loads(capsys.readouterr().out)
    assert [n["name"] for n in got] == ["gone"]
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "pkg/a.py"]) == Exit.OK
    m = json.loads(capsys.readouterr().out)
    assert maplookup.list_nodes(m, "pkg/a.py")  # a child belongs to its part's file


def test_a_for_file_that_imports_nothing_still_has_its_part(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "s", {"solo.py": "def only() -> int:\n    return 1\n"})
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "solo.py"]) == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert any(n.startswith("nothing to add") for n in obj["notes"])
    assert [c["name"] for n in obj["parts"][0]["nodes"] for c in n.get("children", [])] == ["only"]
