"""`rco map --preload` and the lazy fill extract through the facts store and the pool."""
from rco.core import build, fixture, update
from rco.core.canon import tree_to_obj
from rco.store.sqlite import SqliteStore


def _repo(tmp_path):
    files = {f"m{i:02d}/a.py": f"def f{i}():\n    return {i}\n" for i in range(16)}
    return fixture.make_repo(tmp_path / "r", files)


def _stored(store, sha):
    return {r.module: store.get_node(update.NodeKind.TREE, r.module_hash) for r in store.list_by_sha(sha)}


def test_a_second_store_reads_the_extracts_of_the_first(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    calls: list[str] = []
    real = build.nodes_for
    monkeypatch.setattr(build, "nodes_for", lambda src, link: (calls.append(src.path), real(src, link))[1])
    update.update(repo, SqliteStore(tmp_path / "a" / "rco.db"), sha)
    assert len(calls) == 16
    calls.clear()
    update.update(repo, SqliteStore(tmp_path / "b" / "rco.db"), sha)
    assert calls == []


def test_the_lazy_fill_reads_the_extracts_of_a_preload(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    update.update(repo, SqliteStore(tmp_path / "a" / "rco.db"), sha)
    calls: list[str] = []
    real = build.nodes_for
    monkeypatch.setattr(build, "nodes_for", lambda src, link: (calls.append(src.path), real(src, link))[1])
    update.fill(repo, SqliteStore(tmp_path / "b" / "rco.db"), sha)
    assert calls == []


def test_stored_trees_are_byte_identical_at_1_and_4_workers(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    got = {}
    for n in ("1", "4"):
        monkeypatch.setenv("RCO_WORKERS", n)
        monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / f"facts{n}.db"))
        store = SqliteStore(tmp_path / n / "rco.db")
        update.update(repo, store, sha)
        got[n] = _stored(store, sha)
    assert got["1"] == got["4"] and len(got["1"]) == 16
