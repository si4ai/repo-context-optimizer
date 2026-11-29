"""The per-file facts store (card 1373): write-once, user cache, used by build_map."""
import os
from pathlib import Path

import pytest

from rco import extract
from rco.core import build, fixture, gitread
from rco.core.model import Kind, Node
from rco.store import StoreConflict
from rco.store.facts import FactsStore, default_path, open_facts_store
from rco.store.sqlite import open_repo_store


def _vers():
    return extract.versions()


def test_default_path_honours_env_and_is_not_under_rco(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "custom.db"))
    assert default_path() == tmp_path / "custom.db"
    monkeypatch.delenv("RCO_FACTS_DB")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert default_path() == tmp_path / "xdg" / "rco" / "facts.db"
    assert ".rco" not in default_path().parts


def test_put_get_is_write_once(tmp_path):
    s = FactsStore(tmp_path / "facts.db")
    vers, blob, path = _vers(), "abc" * 10 + "def", "a.py"
    nodes = (Node(Kind.FILE, "a.py", "a.py"),)
    s.put(blob, path, vers, False, nodes)
    s.put(blob, path, vers, False, nodes)  # same bytes: no-op
    assert s.get(blob, path, vers, False) == nodes
    other = (Node(Kind.FILE, "a.py", "a.py", attrs=(("x", "1"),)),)
    with pytest.raises(StoreConflict):
        s.put(blob, path, vers, False, other)
    # a version or path or link change is a new key
    s.put(blob, "b.py", vers, False, other)
    s.put(blob, path, vers, True, other)
    assert s.get(blob, path, vers, False) == nodes
    s.close()


def test_open_repo_store_does_not_grow_a_facts_table(tmp_path):
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    store = open_repo_store(repo)
    names = {r[0] for r in store._db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "file_facts" not in names
    assert (repo / ".rco" / "rco.db").is_file()
    store.close()


def test_build_map_writes_facts_and_a_second_map_reads_them(tmp_path, monkeypatch):
    repo, sha = fixture.make_repo(tmp_path / "r", {"pkg/a.py": "def f():\n    return 1\n"})
    calls = {"n": 0}
    real = build._compute_file_nodes

    def counted(src, link):
        calls["n"] += 1
        return real(src, link)

    monkeypatch.setattr(build, "_compute_file_nodes", counted)
    first = build.build_map(repo, sha)
    assert calls["n"] >= 1
    after_first = calls["n"]
    second = build.build_map(repo, sha)
    assert calls["n"] == after_first  # disk facts, no second extract
    assert first == second
    # the checkout store was not created by build_map
    assert not (repo / ".rco" / "rco.db").exists()


def test_facts_land_in_the_user_cache_not_the_checkout(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    build.build_map(repo, sha)
    db = Path(os.environ["RCO_FACTS_DB"])
    assert db.is_file()
    assert db.resolve() != (repo / ".rco" / "rco.db")
    assert not (repo / ".rco").exists()
    entries = {e.path: e for e in gitread.ls_tree(repo, sha)}
    store = open_facts_store()
    hit = store.get(entries["a.py"].blob, "a.py", _vers(), False)
    assert hit is not None and hit[0].path == "a.py"
    store.close()


def test_batch_is_still_write_once(tmp_path):
    s = FactsStore(tmp_path / "facts.db")
    vers, blob, path = _vers(), "abc" * 10 + "ghi", "c.py"
    nodes = (Node(Kind.FILE, "c.py", "c.py"),)
    other = (Node(Kind.FILE, "c.py", "c.py", attrs=(("x", "1"),)),)
    with s.batch():
        s.put(blob, path, vers, False, nodes)
        s.put(blob, path, vers, False, nodes)
    with pytest.raises(StoreConflict):
        with s.batch():
            s.put(blob, path, vers, False, other)
    assert s.get(blob, path, vers, False) == nodes
    s.close()


def test_layer_facts_are_write_once(tmp_path):
    from rco.core.canon import canonical_json
    s = FactsStore(tmp_path / "facts.db")
    s.put_layer("tokens", "k", canonical_json(12))
    s.put_layer("tokens", "k", canonical_json(12))
    assert int(__import__("json").loads(s.get_layer("tokens", "k"))) == 12
    with pytest.raises(StoreConflict):
        s.put_layer("tokens", "k", canonical_json(13))
    s.close()


def test_file_graph_second_call_does_not_recompute(tmp_path, monkeypatch):
    from rco.core import edges, fixture, imports, gitread
    repo, sha = fixture.make_repo(tmp_path / "r", {"pkg/a.py": "import pkg.b\n",
                                                   "pkg/b.py": "x = 1\n",
                                                   "pkg/__init__.py": ""})
    sources = {e.path: gitread.read_blobs(repo, [e.blob])[e.blob]
               for e in gitread.ls_tree(repo, sha) if e.path.endswith(".py")}
    paths = list(sources)
    calls = {"n": 0}
    real = edges.pick

    def counted(lang):
        impl = real(lang)
        class Wrap:
            def __getattr__(self, name):
                return getattr(impl, name)
            def file_edges(self, path, data, f, local=False):
                calls["n"] += 1
                return impl.file_edges(path, data, f, local)
        return Wrap()

    monkeypatch.setattr(edges, "pick", counted)
    first = imports.file_graph(paths, sources)
    after = calls["n"]
    assert after >= 1
    second = imports.file_graph(paths, sources)
    assert calls["n"] == after
    assert first == second


def test_estimate_tokens_hits_the_store():
    from rco.core.forest_model import estimate_tokens
    from rco.store.facts import active, scope
    text = "hello token cache " * 50
    with scope():
        a = estimate_tokens(text)
        store = active()
        rows = store._db.execute("SELECT count(*) FROM layer_facts WHERE kind='tokens'").fetchone()
        assert rows[0] >= 1
        b = estimate_tokens(text)
    assert a == b
