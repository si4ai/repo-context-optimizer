"""Card 1403: `rco map --preload`, `rco map --clear` and lazy fill, and the
clear vs preload race the SPIN cells found (verify/spin, PR #154)."""
import json

import pytest

from rco import cli
from rco.core import update as upd
from rco.core.output import Exit
from rco.store import IndexRow, MemoryStore, NodeKind
from rco.store.sqlite import SqliteStore
from .update_history import make_history


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    return MemoryStore() if request.param == "memory" else SqliteStore(tmp_path / "s" / "rco.db")


@pytest.fixture
def hist(tmp_path):
    return make_history(tmp_path / "repo")


def _complete(store, sha):
    rows = store.list_by_sha(sha)
    return bool(rows) and all(store.get_node(NodeKind.TREE, r.module_hash) for r in rows)


def _p2(store, name="main"):
    """P2: the pointer is absent or every Tree of its SHA is stored."""
    sha = store.get_pointer(name)
    return sha is None or _complete(store, sha)


def test_store_checked_writes_refuse_missing_trees(store):
    rows = (IndexRow("m", "mh1", "th1"),)
    assert store.index_sha("s1", rows, require_trees=True) is False
    assert store.list_by_sha("s1") == ()
    store.put_node(NodeKind.TREE, "mh1", {"t": 1})
    assert store.set_pointer("main", None, "s1", require_trees=True) is False  # no index yet
    assert store.index_sha("s1", rows, require_trees=True) is True
    assert store.set_pointer("main", None, "s1", require_trees=True) is True


def test_store_clear(store):
    store.put_node(NodeKind.TREE, "mh1", {"t": 1})
    store.index_sha("s1", (IndexRow("m", "mh1", "th1"),))
    store.set_pointer("main", None, "s1")
    store.set_pointer("dev", None, "s1")
    store.enqueue("m", "th1")
    store.clear("dev")
    assert store.get_pointer("dev") is None and store.get_pointer("main") == "s1"
    assert store.get_node(NodeKind.TREE, "mh1") is None and store.list_by_sha("s1") == ()
    assert store.queued() == ()
    store.clear()
    assert store.get_pointer("main") is None


@pytest.mark.parametrize("point", ["index", "swap"])
def test_clear_during_preload_never_leaves_a_pointer_without_trees(hist, store, point):
    """clear_on_019 P2/P12: a clear between the Trees check and the index or CAS."""
    repo, shas = hist
    fired = []

    def hook(at, detail):
        if at == point and not fired:
            fired.append(at)
            store.clear()
    r = upd.update(repo, store, shas[0], hook=hook)
    assert fired and r.swapped
    assert store.get_pointer("main") == shas[0] and _p2(store)
    for row in store.list_by_sha(shas[0]):        # P12: the index names stored Trees only
        assert store.get_node(NodeKind.TREE, row.module_hash) is not None


def test_already_published_rebuilds_lost_trees(hist, store):
    repo, shas = hist
    upd.update(repo, store, shas[0])
    lost = store.list_by_sha(shas[0])[0].module_hash
    if isinstance(store, MemoryStore):
        del store.nodes[(NodeKind.TREE.value, lost)]
    else:
        with store._tx() as c:
            c.execute("DELETE FROM node WHERE key=?", (lost,))
    r = upd.update(repo, store, shas[0])
    assert store.get_node(NodeKind.TREE, lost) is not None and _p2(store)
    assert r.extracted


def test_fill_saves_trees_and_index_never_the_pointer(hist, store):
    """code019 P11: after a map read of a SHA its Trees are stored; P10: no pointer move."""
    repo, shas = hist
    upd.update(repo, store, shas[0])
    got = upd.fill(repo, store, shas[2])
    assert got and _complete(store, shas[2]) and store.get_pointer("main") == shas[0]
    assert upd.fill(repo, store, shas[2]) == ()          # warm: nothing to do
    assert store.list_by_sha(shas[2]) == tuple(sorted(store.list_by_sha(shas[2])))


def test_fill_rows_equal_preload_rows(hist, tmp_path):
    repo, shas = hist
    a, b = MemoryStore(), MemoryStore()
    upd.fill(repo, a, shas[3])
    upd.update(repo, b, shas[3])
    assert a.list_by_sha(shas[3]) == b.list_by_sha(shas[3])


def _cli(capsys, *args):
    code = cli.main(list(args))
    return code, capsys.readouterr().out


def test_cli_preload_clear_and_lazy_map(hist, capsys):
    repo, shas = hist
    r = str(repo)
    db = repo / ".rco" / "rco.db"
    code, out = _cli(capsys, "map", "--repo", r, "--preload", shas[0], "--format", "json")
    assert code == Exit.OK and json.loads(out)["swapped"] is True and db.is_file()
    once = SqliteStore(db).dump()
    assert _cli(capsys, "map", "--repo", r, "--preload", shas[0])[0] == Exit.OK
    assert SqliteStore(db).dump() == once                                   # twice equals once
    first = _cli(capsys, "map", "--repo", r, shas[3])                      # lazy fill of shas[3]
    s = SqliteStore(db)
    assert _complete(s, shas[3]) and s.get_pointer("main") == shas[0]
    assert json.loads(first[1])["built"]["source"] == "store"
    code, out = _cli(capsys, "map", "--repo", r, "--clear")
    assert code == Exit.OK and json.loads(out)["cleared"] is True
    assert json.loads(SqliteStore(db).dump()) == {t: [] for t in json.loads(once)}  # no rows left
    code, after = _cli(capsys, "map", "--repo", r, shas[3])                # refills from git
    a, b = json.loads(first[1]), json.loads(after)
    assert b["built"]["source"] == "store" and _complete(SqliteStore(db), shas[3])
    # the same Trees; only prose differs, since --clear drops mined prose by design
    assert a["trees"] == b["trees"] and a["sha"] == b["sha"]
    code, out = _cli(capsys, "map", "--repo", r, "--clear", "--preload", shas[1])
    assert code == Exit.OK and SqliteStore(db).get_pointer("main") == shas[1]


def test_cli_preload_rows_equal_update_rows(hist, tmp_path, capsys):
    repo, shas = hist
    assert _cli(capsys, "map", "--preload", "--repo", str(repo), shas[2])[0] == Exit.OK
    s = SqliteStore(repo / ".rco" / "rco.db")
    via_update = s.dump()
    s.close()  # Windows cannot delete a database file that is still open
    (repo / ".rco" / "rco.db").unlink()
    for p in (repo / ".rco").glob("rco.db-*"):
        p.unlink()
    assert _cli(capsys, "map", "--repo", str(repo), "--preload", shas[2])[0] == Exit.OK
    s = SqliteStore(repo / ".rco" / "rco.db")
    assert s.dump() == via_update
    s.close()


@pytest.mark.parametrize("argv", [["--preload", "--get", "x"], ["--clear", "--for", "a.py"],
                                  ["--name", "dev"]])
def test_cli_store_flags_usage(hist, capsys, argv):
    repo, _ = hist
    assert cli.main(["map", "--repo", str(repo), *argv]) == Exit.USAGE


def test_map_after_preload_reads_module_edges_from_the_store(hist, capsys, monkeypatch):
    # Auditor's rerun: a map right after --preload was no faster, because every
    # map parsed every file's imports again; --preload now stores the edges
    repo, shas = hist
    r = str(repo)
    built = json.loads(_cli(capsys, "map", "--repo", r, shas[3])[1])  # no store: from git
    assert _cli(capsys, "map", "--repo", r, "--preload", shas[3])[0] == Exit.OK
    from rco.core import imports

    def parse_again(*a, **k):
        raise AssertionError("module edges parsed again after --preload")
    monkeypatch.setattr(imports, "module_edges", parse_again)
    code, out = _cli(capsys, "map", "--repo", r, shas[3])
    after = json.loads(out)
    assert code == Exit.OK and after["built"]["source"] == "store"
    strip = lambda f: [{k: v for k, v in e.items() if k != "prose"} for e in f]  # noqa: E731
    assert strip(after["forest"]) == strip(built["forest"])


def test_map_after_preload_reads_unchanged_files_from_the_store(hist, capsys, monkeypatch, tmp_path):
    # Card 1413: after --preload, a map of that sha reads every file's nodes from
    # the store and extracts none, even with an empty per-user facts cache; a map
    # of the next commit takes the unchanged modules' Trees from the store and
    # extracts only the file that commit changed
    repo, shas = hist
    r = str(repo)
    from rco.core import build
    built = json.loads(_cli(capsys, "map", "--repo", r, shas[1])[1])
    assert _cli(capsys, "map", "--repo", r, "--preload", shas[1])[0] == Exit.OK
    extracted: list[str] = []
    real = build._compute_file_nodes

    def counted(src, link):
        extracted.append(src.path)
        return real(src, link)
    monkeypatch.setattr(build, "_compute_file_nodes", counted)
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "empty-facts.db"))
    code, out = _cli(capsys, "map", "--repo", r, shas[1])
    after = json.loads(out)
    assert code == Exit.OK and after["built"]["source"] == "store"
    assert extracted == []
    strip = lambda f: [{k: v for k, v in e.items() if k != "prose"} for e in f]  # noqa: E731
    assert strip(after["forest"]) == strip(built["forest"])
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "empty-facts-2.db"))
    code, out = _cli(capsys, "map", "--repo", r, shas[2])  # C changes util/helpers.py only
    assert code in (Exit.OK, Exit.FINDINGS) and json.loads(out)["built"]["behind"] == 2
    assert extracted == ["util/helpers.py"]


def test_cli_preload_default_prints_counts_and_json_keeps_the_lists(hist, capsys):
    """A cold `rco map --preload` listed every extracted and queued module in JSON,
    too large for a cold agent to read; by default it prints counts, and
    --format json keeps the full rco.update/1 lists."""
    repo, shas = hist
    r = str(repo)
    code, out = _cli(capsys, "map", "--repo", r, "--preload", shas[0])
    assert code == Exit.OK
    assert out.startswith("# rco map --preload  (main: - -> ") and ", published)" in out
    assert "- extracted: 4 module(s)" in out and "- queued for prose: 4 module(s)" in out
    assert "pkg" not in out and len(out.encode()) < 1024
    code, warm = _cli(capsys, "map", "--repo", r, "--preload", shas[0])
    assert code == Exit.OK and "- extracted: 0 module(s)" in warm
    assert "- note: already published" in warm and len(warm.encode()) < 1024
    code, js = _cli(capsys, "map", "--repo", r, "--clear", "--preload", shas[0], "--format", "json")
    obj = json.loads(js)
    assert code == Exit.OK and obj["schema"] == "rco.update/1"
    assert len(obj["extracted"]) == 4 and {"pkg", "util", "db"} <= set(obj["extracted"])
    assert len(obj["queued"]) == 4 and obj["notes"] == ["cleared first"]
    code, md = _cli(capsys, "map", "--repo", r, "--clear", "--preload", shas[0])
    assert code == Exit.OK and "- note: cleared first" in md and "- extracted: 4 module(s)" in md
    code, cleared = _cli(capsys, "map", "--repo", r, "--clear")
    assert code == Exit.OK and json.loads(cleared)["schema"] == "rco.map-clear/1"
    code, plain = _cli(capsys, "map", "--repo", r)
    assert json.loads(plain)["schema"].startswith("rco.")  # a plain map still defaults to JSON
