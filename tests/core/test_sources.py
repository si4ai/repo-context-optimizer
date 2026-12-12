"""rco.core.sources (card 1582): bytes read from git on first use, keys made of blob ids."""
from rco.core import fixture, gitread
from rco.core.sources import Sources, cached_by_blobs, paths_key
from rco.store.facts import scope


def _make(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "r", {"a.py": "A = 1\n", "b.py": "B = 2\n"})
    return repo, gitread.ls_tree(repo, sha)


def test_a_path_is_read_only_when_its_bytes_are_asked_for(tmp_path, monkeypatch):
    repo, ents = _make(tmp_path)
    got = []
    real = gitread._read_blobs
    monkeypatch.setattr(gitread, "_read_blobs", lambda r, want: got.extend(want) or real(r, want))
    src = Sources.git(repo, ents)
    assert "a.py" in src and len(src) == 2 and sorted(src) == ["a.py", "b.py"]
    assert src.blob("a.py") and src.key() and not got
    assert src["a.py"] == b"A = 1\n" and len(got) == 1
    assert src["a.py"] == b"A = 1\n" and len(got) == 1


def test_items_read_every_file_in_one_call_and_subset_shares_the_bytes(tmp_path, monkeypatch):
    repo, ents = _make(tmp_path)
    calls = []
    real = gitread._read_blobs
    monkeypatch.setattr(gitread, "_read_blobs", lambda r, want: calls.append(list(want)) or real(r, want))
    src = Sources.git(repo, ents)
    assert dict(src.items()) == {"a.py": b"A = 1\n", "b.py": b"B = 2\n"} and len(calls) == 1
    sub = src.subset(lambda p: p == "b.py")
    assert list(sub) == ["b.py"] and sub["b.py"] == b"B = 2\n" and len(calls) == 1


def test_the_key_follows_the_blob_ids_not_the_run(tmp_path):
    repo, ents = _make(tmp_path)
    one = Sources.git(repo, ents)
    assert one.key() == Sources.git(repo, ents).key()
    assert one.key(["a.py"]) != one.key(["b.py"]) and paths_key(["b", "a"]) == paths_key(["a", "b"])
    sha = fixture.commit(repo, {"a.py": "A = 3\n"})
    assert Sources.git(repo, gitread.ls_tree(repo, sha)).key() != one.key()


def test_cached_by_blobs_computes_once_for_the_same_parts(tmp_path):
    calls = []

    def compute():
        calls.append(1)
        return {"x": [1]}

    with scope():
        assert cached_by_blobs("kind", ["blob1"], compute) == {"x": [1]}
        assert cached_by_blobs("kind", ["blob1"], compute) == {"x": [1]}
        assert cached_by_blobs("kind", ["blob2"], compute) == {"x": [1]}
    assert len(calls) == 2
