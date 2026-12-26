"""Phase 2 step 5, card 1388: `rco map` is JSON by default, has no budget, and is deterministic."""
import json
import os
from pathlib import Path

import pytest

from rco import cli
from rco.core import build, canon, fixture, mapjson
from rco.core.forest_model import Prose, ProseSource, estimate_tokens, pack_from_obj, pack_to_obj
from rco.core.output import Exit
from rco.core.pack import map_json, pack, pack_markdown
from rco.store import IndexRow, MemoryStore, NodeKind

HERE = Path(__file__).resolve().parents[2]


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _repo(tmp_path, case="forest_basic"):
    return fixture.make_repo(tmp_path / case, _files(HERE / "fixtures" / case))


def _publish(store, repo, sha):
    m = build.build_map(repo, sha)
    for t in m.trees:
        store.put_node(NodeKind.TREE, t.module_hash, canon.tree_to_obj(t))
    store.index_sha(sha, tuple(IndexRow(t.module, t.module_hash, canon.tree_hash(t))
                               for t in m.trees))
    return m


def test_golden_markdown(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False)
    got = pack_markdown(p, "src/app/cli.py")
    golden = HERE / "golden" / "pack_forest_basic.md"
    if os.environ.get("RCO_REGEN") == "1":
        golden.write_bytes(got.encode())
    assert got.encode() == golden.read_bytes()
    # card 1388: used is counted from the JSON the command emits, not the markdown
    assert p.used == estimate_tokens(map_json(p).decode())
    assert "budget" not in got


def test_whole_repo_map_is_forest_and_every_stored_tree(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha)
    m = build.build_map(repo, sha)
    assert [canon.tree_to_obj(t) for t in p.trees] == [canon.tree_to_obj(t) for t in m.trees]
    assert [e.id for e in p.forest][:3] == [".", "db", "src/app"]
    s = MemoryStore()
    _publish(s, repo, sha)
    stored = pack(repo, sha, store=s)
    obj = pack_to_obj(stored)
    exts = tuple((a, b) for a, b in obj["extractors"])
    # the map's shorter form reads back to the stored Trees, key for key
    assert [canon.tree_to_obj(mapjson.tree_from_obj(t, exts)) for t in obj["trees"]] == [
        s.get_node(NodeKind.TREE, r.module_hash) for r in s.list_by_sha(sha)]


def test_for_gives_imported_trees(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["src/app/core/engine.py"], fit_to_imports=False)
    # card 1340: the files engine.py imports, not its own module
    assert [t.module for t in p.trees] == ["src/app/util"]
    assert {n.path for t in p.trees for n in t.nodes} == {"src/app/util/helpers.py"}
    # the --for Forest is the owner and the modules of the imported files
    assert {e.id for e in p.forest} == {"src/app/core", "src/app/util"}
    assert pack_from_obj(pack_to_obj(p)) == p


def test_for_forest_is_owners_and_one_hop(tmp_path):
    repo, sha = _repo(tmp_path)
    paths = ["src/app/core/engine.py", "src/app/cli.py"]
    full = pack(repo, sha, paths, fit_to_imports=False)
    owners = {"src/app", "src/app/core"}
    assert owners <= {e.id for e in full.forest}
    plain = pack(repo, sha)
    assert {e.id for e in full.forest} <= {e.id for e in plain.forest}


def test_no_budget_keys_in_the_map(tmp_path):
    repo, sha = _repo(tmp_path)
    obj = pack_to_obj(pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False))
    assert obj["schema"] == "rco.agentmap/2"
    assert not {"budget", "hop", "trimmed"} & set(obj)


def test_byte_identical_across_runs(tmp_path):
    repo, sha = _repo(tmp_path)
    a = map_json(pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False))
    b = map_json(pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False))
    assert a == b


def test_empty_repo_empty_map_exit_0(tmp_path, capsys):
    repo, sha = fixture.make_repo(tmp_path / "empty", {})
    p = pack(repo, sha)
    assert p.forest == () and p.trees == () and p.stale == ()
    assert cli.main(["map", "--repo", str(repo)]) == Exit.OK


def test_stale_prose_shown_and_exit_1(tmp_path):
    repo, sha = _repo(tmp_path)
    s = MemoryStore()
    _publish(s, repo, sha)
    s.put_prose("src/app/util", Prose("Helpers for clamp.", ProseSource.MINED, "sha256:old"))
    m = build.build_map(repo, sha)
    core = next(t for t in m.trees if t.module == "src/app/core")
    s.put_prose("src/app/core", Prose("Engine.", ProseSource.MINED, canon.tree_hash(core)))
    p = pack(repo, sha, store=s, fit_to_imports=False)
    assert p.stale == ("src/app/util",)
    text = pack_markdown(p)
    assert "- src/app/util: Helpers for clamp. [stale]" in text
    assert "- src/app/core: Engine. (depends on" in text
    from rco.core.pack import PackReport
    assert PackReport(p).exit_code() == Exit.FINDINGS
    assert "built from git" not in " ".join(p.notes)  # read from the store


def test_map_without_store_writes_nothing(tmp_path):
    repo, sha = _repo(tmp_path)
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "src/app/cli.py"]) == Exit.OK
    assert not (repo / ".rco").exists()
    assert fixture.git(repo, "status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("argv", [["pack"], ["outline"], ["map", "--budget", "200"],
                                  ["baseline", "--budget", "200"],
                                  ["metrics", "measure", "--base", "HEAD", "--head", "HEAD",
                                   "--pr", "1", "--budget", "200"]])
def test_pack_outline_and_budget_are_usage_errors(tmp_path, capsys, argv):
    repo, _ = _repo(tmp_path)
    assert cli.main([*argv, "--repo", str(repo)]) == Exit.USAGE


def test_cli_default_is_json_and_markdown_is_the_same_object(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    assert cli.main(["map", "--repo", str(repo), "--for", "src/app/cli.py", "--format", "json"]) == Exit.OK
    raw = capsys.readouterr().out
    out = json.loads(raw)
    assert out["schema"] == "rco.agentmap/2" and out["used"] == estimate_tokens(raw)
    assert cli.main(["map", "--repo", str(repo), "--for", "src/app/cli.py",
                     "--format", "markdown"]) == Exit.OK
    md = capsys.readouterr().out
    assert md == pack_markdown(pack_from_obj(out), "src/app/cli.py")
    # tree is read whole by an agent: Markdown by default, JSON with --json
    assert cli.main(["tree", "--repo", str(repo), "--json"]) == Exit.OK
    assert json.loads(capsys.readouterr().out)["schema"] == "rco.map/1"


def test_pack_unmatched_for_warns_and_keeps_stdout(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    plain = cli.main(["map", "--repo", str(repo)])
    out_plain = capsys.readouterr()
    code = cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "no/such/file.py"])
    out = capsys.readouterr()
    assert code == Exit.OK and plain == Exit.OK
    got, want = json.loads(out.out), json.loads(out_plain.out)
    assert "no module owns the --for paths" in got.pop("notes")
    want.pop("notes")
    got.pop("used"), want.pop("used")
    assert got == want
    assert "no module owns the --for paths" in out.err
    assert "no/such/file.py" in out.err


def test_no_commit_repo_empty_map_exit_0(tmp_path, capsys):
    repo = tmp_path / "empty"
    repo.mkdir()
    fixture.git(repo, "init", "-q", "-b", "main")
    assert cli.main(["map", "--repo", str(repo)]) == Exit.OK
    out = capsys.readouterr()
    assert json.loads(out.out)["sha"] == "HEAD"
    assert "not a commit" not in out.err


def test_backslash_for_paths_match_forward_slash(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    fwd, back = "src/app/cli.py", "src\\app\\cli.py"
    a = pack_to_obj(pack(repo, sha, [back], fit_to_imports=False))
    b = pack_to_obj(pack(repo, sha, [fwd], fit_to_imports=False))
    assert a == b
    assert build.build_map(repo, sha, [back]) == build.build_map(repo, sha, [fwd])
    for cmd in ("tree", "map"):
        assert cli.main([cmd, "--repo", str(repo), "--format", "json", "--for", fwd]) == Exit.OK
        want = capsys.readouterr()
        assert cli.main([cmd, "--repo", str(repo), "--format", "json", "--for", back]) == Exit.OK
        got = capsys.readouterr()
        assert "no module owns" not in got.err and want.err == got.err
        assert got.out == want.out


def test_for_follows_string_literal_imports_and_registry_names(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "strings", {
        "pkg/__init__.py": "",
        "pkg/g.py": "def run(x: int) -> int:\n    return x\n",
        "pkg/h.py": "def other(x: int) -> int:\n    return x\n",
        "pkg/unrelated.py": "def lonely() -> None:\n    return None\n",
        "pkg/f_call.py": (
            "import importlib\n\n"
            "def load():\n"
            "    return importlib.import_module(\"pkg.g\")\n"
        ),
        "pkg/f_registry.py": "PLUGINS = {\"other\": \"pkg.h:other\"}\n",
        "pkg/f_dynamic.py": "import importlib\n\ndef load(n):\n    return importlib.import_module(f\"pkg.{n}\")\n",
    })
    def files(*for_paths):
        p = pack(repo, sha, list(for_paths), fit_to_imports=False)
        return {n.path for t in p.trees for n in t.nodes}
    assert files("pkg/f_call.py") == {"pkg/g.py"}
    assert files("pkg/f_registry.py") == {"pkg/h.py"}
    assert files("pkg/f_dynamic.py") == set()  # a computed name is not read
    a = map_json(pack(repo, sha, ["pkg/f_call.py"], fit_to_imports=False))
    b = map_json(pack(repo, sha, ["pkg/f_call.py"], fit_to_imports=False))
    assert a == b
