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


# default_path reads LOCALAPPDATA on Windows and XDG_CACHE_HOME elsewhere
CACHE_HOME = "LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME"


def test_default_path_honours_env_and_is_not_under_rco(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "custom.db"))
    assert default_path() == tmp_path / "custom.db"
    monkeypatch.delenv("RCO_FACTS_DB")
    monkeypatch.setenv(CACHE_HOME, str(tmp_path / "xdg"))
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


def test_get_keys_on_path_and_versions(tmp_path):
    s = FactsStore(tmp_path / "facts.db")
    vers, blob = _vers(), "abc" * 10 + "123"
    at_a = (Node(Kind.FILE, "a.py", "a.py"),)
    at_b = (Node(Kind.FILE, "b.py", "b.py"),)
    s.put(blob, "a.py", vers, False, at_a)
    s.put(blob, "b.py", vers, False, at_b)
    # the same blob at two paths: each path gets its own nodes back
    assert s.get(blob, "a.py", vers, False) == at_a
    assert s.get(blob, "b.py", vers, False) == at_b
    # another extractor versions tuple is a miss, not the old nodes
    other_vers = tuple((name, ver + "+next") for name, ver in vers)
    assert other_vers != vers
    assert s.get(blob, "a.py", other_vers, False) is None
    assert s.get(blob, "a.py", vers + (("extra", "1"),), False) is None
    s.close()


@pytest.mark.skipif(os.name == "nt", reason="Windows directories have no POSIX 0700 mode bits to check")
def test_new_cache_dirs_are_private(tmp_path):
    db = tmp_path / "xdg" / "rco" / "facts.db"
    s = FactsStore(db)
    assert s.usable
    assert (db.parent.stat().st_mode & 0o777) == 0o700
    assert (db.parent.parent.stat().st_mode & 0o777) == 0o700
    s.close()


def _pack_out(capsys, repo, sha):
    from rco import cli
    assert cli.main(["map", sha, "--repo", str(repo)]) == 0
    return capsys.readouterr()


def _ro_dir(tmp_path):
    d = tmp_path / "ro"
    d.mkdir()
    d.chmod(0o500)
    return d


@pytest.mark.parametrize("case", ["read_only_dir", "cache_home_is_a_file", "random_bytes",
                                  "sqlite_header_plus_garbage"])
def test_an_unusable_cache_runs_without_it(tmp_path, monkeypatch, capsys, case):
    if case == "read_only_dir" and hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root ignores directory modes")
    if case == "read_only_dir" and os.name == "nt":
        pytest.skip("chmod does not make a directory read-only on Windows")
    repo, sha = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def run() -> int:\n    return 1\n",
        "pkg/b.py": "from pkg.a import run\n\n\ndef main() -> int:\n    return run()\n",
    })
    want = build.build_map(repo, sha)
    want_pack = _pack_out(capsys, repo, sha).out

    if case == "read_only_dir":
        monkeypatch.delenv("RCO_FACTS_DB")
        monkeypatch.setenv(CACHE_HOME, str(_ro_dir(tmp_path)))
    elif case == "cache_home_is_a_file":
        f = tmp_path / "cache-file"
        f.write_text("not a dir\n")
        monkeypatch.delenv("RCO_FACTS_DB")
        monkeypatch.setenv(CACHE_HOME, str(f))
    else:
        bad = tmp_path / f"{case}.db"
        head = b"SQLite format 3\x00" if case == "sqlite_header_plus_garbage" else b""
        bad.write_bytes(head + bytes((i * 131 + 7) % 256 for i in range(8192)))
        monkeypatch.setenv("RCO_FACTS_DB", str(bad))

    assert build.build_map(repo, sha) == want
    got = _pack_out(capsys, repo, sha)
    assert got.out == want_pack
    assert "facts cache" in got.err and "internal error" not in got.err
    for cmd in (["tree", sha], ["baseline", "--last", "1"]):
        from rco import cli
        assert cli.main([*cmd, "--repo", str(repo)]) in (0, 2)
        assert "internal error" not in capsys.readouterr().err


_HOLDER = r"""
import sqlite3, sys, time
from rco.store.facts import FactsStore
from rco import extract
from rco.core.model import Kind, Node
db, mode, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
if mode == "batch":
    s = FactsStore(db)
    with s.batch():
        s.put("f" * 40, "held.py", extract.versions(), False, (Node(Kind.FILE, "held.py", "held.py"),))
        print("ready", flush=True)
        time.sleep(secs)
    s.close()
else:
    c = sqlite3.connect(db, isolation_level=None)
    c.execute("BEGIN IMMEDIATE")
    print("ready", flush=True)
    time.sleep(secs)
    c.execute("ROLLBACK")
"""


def _hold(db, mode, secs):
    """Start another process that holds db (a batch, or a raw write lock) for secs."""
    import subprocess
    import sys
    import rco
    env = dict(os.environ, PYTHONPATH=str(Path(rco.__file__).resolve().parents[1]))
    p = subprocess.Popen([sys.executable, "-c", _HOLDER, str(db), mode, str(secs)],
                         stdout=subprocess.PIPE, text=True, env=env)
    assert p.stdout.readline().strip() == "ready"
    return p


def _small_repo(tmp_path):
    return fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def run() -> int:\n    return 1\n",
        "pkg/b.py": "from pkg.a import run\n\n\ndef main() -> int:\n    return run()\n",
    })


def test_a_batch_in_another_process_does_not_block_this_one(tmp_path):
    from rco.store.facts import scope
    db = Path(os.environ["RCO_FACTS_DB"])
    FactsStore(db).close()
    repo, sha = _small_repo(tmp_path)
    holder = _hold(db, "batch", 3)
    try:
        s = FactsStore(db, timeout=0.5)
        with scope(s):
            got = build.build_map(repo, sha)
        assert s.usable  # wrote its own facts without waiting for the other batch
        entries = {e.path: e for e in gitread.ls_tree(repo, sha)}
        assert s.get(entries["pkg/a.py"].blob, "pkg/a.py", _vers(), False) is not None
        s.close()
    finally:
        assert holder.wait(timeout=30) == 0
    with scope(FactsStore(tmp_path / "fresh.db")):
        assert got == build.build_map(repo, sha)
    s = FactsStore(db)
    assert s.get("f" * 40, "held.py", _vers(), False) is not None  # the batch landed on exit
    s.close()


def test_a_write_lock_held_too_long_runs_without_the_cache(tmp_path, monkeypatch, capsys):
    from rco import cli
    from rco.store import facts
    repo, sha = _small_repo(tmp_path)
    assert cli.main(["map", sha, "--repo", str(repo)]) == 0
    want = capsys.readouterr().out
    db = tmp_path / "locked.db"
    FactsStore(db).close()
    monkeypatch.setenv("RCO_FACTS_DB", str(db))
    monkeypatch.setattr(facts, "open_facts_store",
                        lambda: FactsStore(facts.default_path(), timeout=0.3))
    holder = _hold(db, "lock", 5)
    try:
        assert cli.main(["map", sha, "--repo", str(repo)]) == 0
        got = capsys.readouterr()
    finally:
        assert holder.wait(timeout=30) == 0
    assert got.out == want
    assert "facts cache" in got.err and "internal error" not in got.err


def test_a_failed_batch_writes_nothing(tmp_path):
    s = FactsStore(tmp_path / "facts.db")
    vers, blob = _vers(), "abc" * 10 + "999"
    nodes = (Node(Kind.FILE, "d.py", "d.py"),)
    with pytest.raises(RuntimeError):
        with s.batch():
            s.put(blob, "d.py", vers, False, nodes)
            assert s.get(blob, "d.py", vers, False) == nodes  # a batch sees its own puts
            raise RuntimeError("stop")
    assert s.get(blob, "d.py", vers, False) is None
    s.close()


def test_layer_keys_see_every_input():
    """Warm layer facts match cold ones when only one key input differs."""
    from rco.core import edges
    from rco.core.forest_model import estimate_tokens
    from rco.prose import derive
    from rco.store.facts import scope
    data = b"import pkg.b\n"
    with_b = {"pkg/__init__.py": b"", "pkg/a.py": data, "pkg/b.py": b"x = 1\n"}
    no_b = {"pkg/__init__.py": b"", "pkg/a.py": data, "pkg/c.py": b"x = 1\n"}
    f_with, f_without = (edges.repo_facts(frozenset(s), s) for s in (with_b, no_b))
    cold_edges = [edges.file_edges("pkg/a.py", data, f) for f in (f_with, f_without)]
    assert cold_edges[0] != cold_edges[1]  # same file bytes, other repo facts
    one = b"def f():\n    g()\n"
    two = b"def h():\n    k(1)\n"
    cold_calls = [derive._py_call_facts("m.py", d) for d in (one, two)]
    assert cold_calls[0] != cold_calls[1]  # same path, other bytes
    texts = ("ab" * 60, "a b " * 30)  # same length, other text
    cold_tokens = [estimate_tokens(t) for t in texts]
    with scope():
        assert [edges.file_edges("pkg/a.py", data, f) for f in (f_with, f_without)] == cold_edges
        assert [derive._py_call_facts("m.py", d) for d in (one, two)] == cold_calls
        assert [estimate_tokens(t) for t in texts] == cold_tokens
