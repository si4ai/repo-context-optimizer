"""Card 1315: the pack names the commit and source it came from and warns when the code moved on."""
import json

import pytest

from rco import cli
from rco.core import build, canon, fixture
from rco.core.forest_model import pack_from_obj, pack_to_obj
from rco.core.output import Exit
from rco.core.pack import PackReport, pack, pack_markdown
from rco.store import IndexRow, MemoryStore, NodeKind
from ..update_history import make_history

FOR = ["pkg/core.py"]


def _publish(store, repo, sha):
    m = build.build_map(repo, sha)
    for t in m.trees:
        store.put_node(NodeKind.TREE, t.module_hash, canon.tree_to_obj(t))
    store.index_sha(sha, tuple(IndexRow(t.module, t.module_hash, canon.tree_hash(t))
                               for t in m.trees))


def _md(p, paths=FOR):
    return pack_markdown(p, " ".join(paths))


def _built_line(text):
    (line,) = [x for x in text.splitlines() if x.startswith("# built from ")]
    return line


def _warning(text):
    w = [x for x in text.splitlines() if x.startswith("# warning: changed since this map: ")]
    return w[0] if w else None


def test_header_current(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    text = _md(pack(repo, shas[-1], FOR, fit_to_imports=False))
    assert _built_line(text) == (f"# built from {shas[-1][:7]} (git); HEAD {shas[-1][:7]}; "
                                 "current; working tree matches")
    assert _warning(text) is None
    lines = text.splitlines()
    assert lines.index(_built_line(text)) == 1 < lines.index("## Forest")


def test_explicit_old_sha_behind(tmp_path):
    # A, then B changes pkg/core.py; pack A while HEAD is B
    repo, shas = make_history(tmp_path / "r")
    fixture.git(repo, "reset", "-q", "--hard", shas[1])
    text = _md(pack(repo, shas[0], FOR, fit_to_imports=False))
    assert f"# built from {shas[0][:7]} (git); HEAD {shas[1][:7]}; 1 commit behind HEAD;" \
        in _built_line(text)
    assert _built_line(text).endswith("working tree 1 file differs")
    assert _warning(text) == "# warning: changed since this map: pkg/core.py"


def test_many_commits_behind_and_off_history(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    p = pack(repo, shas[0], FOR, fit_to_imports=False)
    assert p.built.behind == 4 and "4 commits behind HEAD" in _built_line(_md(p))
    fixture.git(repo, "checkout", "-q", "--orphan", "other")
    fixture.commit(repo, {"pkg/core.py": "def run(x: int) -> int:\n    return 0\n"}, "other")
    p = pack(repo, shas[0], FOR, fit_to_imports=False)
    assert p.built.behind is None and "not on HEAD's history" in _built_line(_md(p))


def test_dirty_tree_warns(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    (repo / "pkg" / "core.py").write_text("def run(x: int) -> int:\n    return 2\n")
    (repo / "pkg" / "new.py").write_text("VALUE = 1\n")  # untracked, same module
    (repo / "util" / "helpers.py").write_text("X = 1\n")  # another module
    p = pack(repo, shas[-1], FOR, fit_to_imports=False)
    assert p.built.source == "worktree" and p.sha != shas[-1]
    assert p.built.differs == ("pkg/core.py", "pkg/new.py")
    text = _md(p)
    assert _built_line(text).endswith("current; working tree included (2 files)")
    assert _warning(text) is None
    assert "# working tree included: pkg/core.py, pkg/new.py" in text.splitlines()
    # with no --for every changed path counts, but only the count is shown
    whole = pack(repo, shas[-1])
    assert whole.built.differs == ("pkg/core.py", "pkg/new.py", "util/helpers.py")
    assert _built_line(pack_markdown(whole)).endswith("working tree included (3 files)")
    assert _warning(pack_markdown(whole)) is None


def test_warning_caps_names(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    for i in range(12):
        (repo / "pkg" / f"n{i:02d}.py").write_text("")
    text = _md(pack(repo, shas[-1], FOR, fit_to_imports=False))
    inc = [x for x in text.splitlines() if x.startswith("# working tree included: ")]
    assert inc and inc[0].endswith("pkg/n09.py (+2 more)") and inc[0].count(", ") == 9
    assert _warning(text) is None


def test_rco_dir_is_not_a_change(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK  # creates .rco/
    assert pack(repo, shas[-1], FOR, fit_to_imports=False).built.differs == ()


def test_source_line(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    assert "(git)" in _built_line(_md(pack(repo, shas[-1], FOR, store=MemoryStore(), fit_to_imports=False)))
    s = MemoryStore()
    _publish(s, repo, shas[-1])
    p = pack(repo, shas[-1], FOR, store=s, fit_to_imports=False)
    assert p.built.source == "store" and "(store)" in _built_line(_md(p))


def test_json_built_and_roundtrip(tmp_path):
    repo, shas = make_history(tmp_path / "r")
    (repo / "pkg" / "core.py").write_text("")
    p = pack(repo, shas[0], FOR, fit_to_imports=False)
    obj = pack_to_obj(p)
    assert obj["schema"] == "rco.agentmap/2"
    assert obj["built"] == {"source": "git", "head": shas[-1], "behind": 4,
                            "differs": ["pkg/core.py"]}
    assert pack_from_obj(json.loads(json.dumps(obj))) == p
    old = {k: v for k, v in obj.items() if k != "built"}  # an older shape is refused
    with pytest.raises(ValueError, match="missing keys"):
        pack_from_obj(old)


def test_exit_0_with_warning(tmp_path, capsys):
    repo, shas = make_history(tmp_path / "r")
    (repo / "pkg" / "core.py").write_text("")
    assert cli.main(["map", "--repo", str(repo), "--for", *FOR, "--format", "markdown"]) == Exit.OK
    out = capsys.readouterr().out
    assert _warning(out) is None
    assert "working tree included: pkg/core.py" in out
    assert PackReport(pack(repo, shas[-1], FOR, fit_to_imports=False)).exit_code() == Exit.OK


def test_worktree_line_names_the_dirty_file(tmp_path):
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "fixtures" / "forest_basic"
    files = {f.relative_to(root).as_posix(): f.read_bytes()
             for f in sorted(root.rglob("*")) if f.is_file()}
    repo, sha = fixture.make_repo(tmp_path / "fb", files)
    cli = repo / "src" / "app" / "cli.py"
    cli.write_text(cli.read_text() + "\n# dirty\n")
    p = pack(repo, sha, ["src/app/cli.py"], fit_to_imports=False)
    text = _md(p, ["src/app/cli.py"])
    assert _built_line(text).endswith("current; working tree included (1 file)")
    assert _warning(text) is None
    assert "# working tree included: src/app/cli.py" in text.splitlines()


def _edit_repo(tmp_path):
    files = {
        "app/__init__.py": "",
        "app/user.py": (
            "from lib.svc import work\n\n"
            "def use() -> int:\n"
            "    return work(1)\n"
        ),
        "lib/__init__.py": "",
        "lib/svc.py": (
            "def work(x: int) -> int:\n"
            "    return x\n"
        ),
    }
    return fixture.make_repo(tmp_path / "edits", files)


def _tree_paths(p):
    return {n.path for t in p.trees for n in t.nodes}


def test_pack_includes_uncommitted_edit_to_an_imported_file(tmp_path):
    repo, sha = _edit_repo(tmp_path)
    (repo / "lib" / "svc.py").write_text(
        "def work(x: int, y: int=0) -> int:\n    return x + y\n\n"
        "def extra(x: int) -> int:\n    return x * 2\n"
    )
    p = pack(repo, sha, ["app/user.py"], fit_to_imports=False)
    text = pack_markdown(p, "app/user.py")
    assert "lib/svc.py" in _tree_paths(p)
    assert "def work(x: int, y: int=0) -> int" in text and "def extra" not in text  # extra is not named by app/user.py
    # the pack names a worktree snapshot, not a stale warning
    assert "def work(x: int, y: int=0) -> int" in text and "def extra" not in text  # extra is not named by app/user.py
    assert "changed since this map" not in text
    assert "working tree included" in text
    # same dirty tree, same output
    p2 = pack(repo, sha, ["app/user.py"], fit_to_imports=False)
    assert pack_markdown(p2, "app/user.py") == text
    assert p.sha == p2.sha != sha


MARKER = "unique_pack_worktree_marker_zz9"


def test_pack_follows_a_new_import_added_in_the_working_tree(tmp_path):
    repo, sha = _edit_repo(tmp_path)
    (repo / "lib" / "other.py").write_text(
        f"def {MARKER}() -> int:\n    return 0\n"
    )
    (repo / "app" / "user.py").write_text(
        f"from lib.svc import work\nfrom lib.other import {MARKER}\n\n"
        f"def use() -> int:\n    return work(1) + {MARKER}()\n"
    )
    p = pack(repo, sha, ["app/user.py"], fit_to_imports=False)
    assert _tree_paths(p) == {"lib/svc.py", "lib/other.py"}
    text = pack_markdown(p, "app/user.py")
    assert MARKER in text and "def work" in text
    assert "changed since this map" not in text
    # a clean checkout of the same commit does not include the marker
    fixture.git(repo, "checkout", "-q", "--", ".")
    (repo / "lib" / "other.py").unlink()
    clean = pack_markdown(pack(repo, sha, ["app/user.py"], fit_to_imports=False),
                          "app/user.py")
    assert MARKER not in clean


def test_explicit_sha_still_ignores_the_working_tree(tmp_path):
    repo, sha = _edit_repo(tmp_path)
    (repo / "lib" / "svc.py").write_text(
        "def work(x: int, y: int=0) -> int:\n    return x + y\n\n"
        "def extra(x: int) -> int:\n    return x * 2\n"
    )
    # packing that commit, named explicitly while HEAD is the same, would
    # include the worktree (it is current HEAD). Make a second commit so
    # the first sha is historical, then dirty the tree.
    fixture.commit(repo, {"app/user.py": "from lib.svc import work\n\n"
                                         "def use() -> int:\n    return work(2)\n"}, "move")
    # dirty vs the new HEAD; pack the previous sha
    (repo / "lib" / "svc.py").write_text(
        "def work(x: int, y: int=0) -> int:\n    return x + y\n\n"
        "def extra(x: int) -> int:\n    return x * 2\n"
    )
    p = pack(repo, sha, ["app/user.py"], fit_to_imports=False)
    text = pack_markdown(p, "app/user.py")
    assert p.sha == sha
    assert "def extra" not in text
    assert "changed since this map" in text


def test_published_store_does_not_hide_working_tree_edits(tmp_path):
    repo, sha = _edit_repo(tmp_path)
    s = MemoryStore()
    _publish(s, repo, sha)
    (repo / "lib" / "svc.py").write_text(
        "def work(x: int, y: int=0) -> int:\n    return x + y\n\n"
        "def extra(x: int) -> int:\n    return x * 2\n"
    )
    p = pack(repo, sha, ["app/user.py"], store=s, fit_to_imports=False)
    assert "def work(x: int, y: int=0) -> int" in pack_markdown(p, "app/user.py")  # the edit to the named symbol shows
    assert p.built.source == "worktree"
