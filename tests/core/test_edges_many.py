"""file_edges_many: the same edges as file_edges, from stored layers or a worker pool."""
import pytest

from rco.core.edges import file_edges, file_edges_many, repo_facts
from rco.store import facts


def _repo():
    files = {}
    for i in range(24):
        files[f"pkg/m{i:02d}.py"] = f"import pkg.m{(i + 1) % 24:02d}\nfrom pkg import m{(i + 5) % 24:02d}\n".encode()
    for i in range(6):
        files[f"src/p/C{i}.java"] = (f"package p;\nimport p.C{(i + 1) % 6};\nclass C{i} {{}}\n").encode()
    files["notes.txt"] = b"hello"
    return files


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))


def _items(files):
    return sorted(files.items())


def test_edges_of_many_files_equal_the_edges_of_each_file(db):
    files = _repo()
    f = repo_facts(frozenset(files), files)
    want = {p: file_edges(p, d, f) for p, d in files.items()}
    assert file_edges_many(_items(files), f) == want
    assert want["pkg/m00.py"] == ("pkg/m01.py", "pkg/m05.py") and want["notes.txt"] == ()


@pytest.mark.parametrize("workers", ["0", "1", "4", "8"])
def test_the_edges_are_the_same_at_every_worker_count(db, monkeypatch, workers):
    files = _repo()
    f = repo_facts(frozenset(files), files)
    monkeypatch.setenv("RCO_WORKERS", "1")
    want = file_edges_many(_items(files), f)
    monkeypatch.setenv("RCO_WORKERS", workers)
    with facts.scope():
        got = file_edges_many(_items(files), f)
    assert got == want and list(got) == list(want)


def test_computed_edges_are_stored_and_read_back_without_computing(db, monkeypatch):
    files = _repo()
    f = repo_facts(frozenset(files), files)
    monkeypatch.setenv("RCO_WORKERS", "4")
    with facts.scope() as store:
        first = file_edges_many(_items(files), f)
        assert _count(store) == len(files) - 1
    from rco.core import edges
    monkeypatch.setattr(edges, "_edges_chunk", lambda job: pytest.fail("computed a stored edge"))
    with facts.scope():
        assert file_edges_many(_items(files), f) == first


def _count(store):
    return store._db.execute("SELECT COUNT(*) FROM layer_facts WHERE kind = 'file_edges'").fetchone()[0]


def test_files_this_process_already_scanned_are_not_sent_to_workers(db, monkeypatch):
    from rco.core import coord, memo
    files = _repo()
    f = repo_facts(frozenset(files), files)
    monkeypatch.setenv("RCO_WORKERS", "4")
    monkeypatch.setattr(coord, "run_jobs", lambda *a, **k: pytest.fail("used the pool"))
    with memo.scope():
        for i in range(len(files)):
            memo.store("scan", i, object())
        with facts.scope():
            assert file_edges_many(_items(files), f)["pkg/m00.py"] == ("pkg/m01.py", "pkg/m05.py")
