"""Card 1594 step 1: a reader reads content only on a miss and keys every view by source kind."""
from __future__ import annotations

import pytest

from rco.core import fixture, gitread
from rco.core.reader import AbstractCache, AbstractSource, BaseReader, GitSource, SqliteCache
from rco.core.sources import Sources


class MemorySource(AbstractSource):
    """A source over a dict, as a zip or another version-control system would be."""

    def __init__(self, kind: str, data: dict[str, bytes]) -> None:
        self.kind = kind
        self.data = data
        self.asked: list[list[str]] = []

    def read(self, ids):
        self.asked.append(list(ids))
        return {i: self.data[i] for i in ids}


class DictCache(AbstractCache):
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], bytes] = {}
        self.gets = 0

    def get(self, view, keys):
        self.gets += 1
        return {k: self.rows[(view, k)] for k in keys if (view, k) in self.rows}

    def put(self, view, items):
        for k, v in items.items():
            self.rows.setdefault((view, k), v)


class Length(BaseReader):
    """A view of the bytes alone (no path in the value)."""

    name = "len"

    def build(self, path, data, **ctx):
        return {"n": len(data)}


class Size(BaseReader):
    """A view defines only its name, version and build."""

    name = "size"
    version = "7"

    def build(self, path, data, **ctx):
        return {"n": len(data), "path": path}


def _sources(source, files, cache=None):
    ents = [gitread.Entry(path=p, mode="100644", blob=b) for p, b in files.items()]
    return Sources(None, ents, reader=BaseReader(source, cache))


def test_a_source_and_a_cache_must_say_how_they_read_and_store():
    with pytest.raises(TypeError):
        AbstractSource()  # type: ignore[abstract]
    with pytest.raises(TypeError):
        AbstractCache()  # type: ignore[abstract]


def test_the_git_source_reads_blobs_and_counts_them(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n", "b.py": "y = 2\n"})
    ents = {e.path: e.blob for e in gitread.ls_tree(root, base)}
    gitread.BLOB_READS.clear()
    got = GitSource(root).read([ents["a.py"], ents["b.py"]])
    assert got == {ents["a.py"]: b"x = 1\n", ents["b.py"]: b"y = 2\n"}
    assert sorted(GitSource.BLOB_READS) == sorted(ents.values())
    assert GitSource.BLOB_READS is gitread.BLOB_READS


def test_sources_reads_through_its_reader_and_existing_callers_keep_working(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    ents = gitread.ls_tree(root, base)
    plain = Sources(root, ents)
    assert isinstance(plain.reader.source, GitSource) and plain.reader.kind == "git"
    mem = MemorySource("mem", {ents[0].blob: b"from memory"})
    through = Sources(root, ents, reader=BaseReader(mem, DictCache()))
    assert through["a.py"] == b"from memory" and mem.asked == [[ents[0].blob]]
    assert through.subset(lambda p: True).reader is through.reader


def test_a_view_reads_misses_in_one_batch_and_a_hit_reads_nothing():
    cache = DictCache()
    src_obj = MemorySource("mem", {"id1": b"abc", "id2": b"de"})
    src = _sources(src_obj, {"a": "id1", "b": "id2"}, cache)
    view = src.reader.like(Size)
    first = view.get(src, ["a", "b"])
    assert first == {"a": {"n": 3, "path": "a"}, "b": {"n": 2, "path": "b"}}
    assert len(src_obj.asked) == 1 and sorted(src_obj.asked[0]) == ["id1", "id2"]
    again = view.get(_sources(src_obj, {"a": "id1", "b": "id2"}, cache), ["a", "b"])
    assert again == first and len(src_obj.asked) == 1  # hits read nothing
    # a view that does not depend on the path is keyed by content id: the same blob under
    # another path is a hit and reads nothing
    same = _sources(src_obj, {"c": "id1"}, cache)
    assert same.reader.like(Length).get(same, ["c"]) == {"c": {"n": 3}}
    assert len(src_obj.asked) == 2 and sorted(src_obj.asked[1]) == ["id1"]
    again = _sources(src_obj, {"d": "id1"}, cache)
    assert again.reader.like(Length).get(again, ["d"]) == {"d": {"n": 3}} and len(src_obj.asked) == 2


def test_a_new_view_version_is_a_new_row():
    cache = DictCache()
    src_obj = MemorySource("mem", {"i": b"abcd"})
    src = _sources(src_obj, {"a": "i"}, cache)
    got = src.reader.like(Size).get(src, ["a"])
    Size.version = "8"
    try:
        fresh = _sources(src_obj, {"a": "i"}, cache)  # a new run: nothing read into memory yet
        assert fresh.reader.like(Size).get(fresh, ["a"]) == got
        assert len(src_obj.asked) == 2  # the old version's row is not read: a miss
    finally:
        Size.version = "7"
    assert len(cache.rows) == 2


def test_the_same_content_id_in_two_source_kinds_is_two_cache_rows():
    cache = DictCache()
    zip_ = MemorySource("zip", {"7": b"zip bytes"})
    svn = MemorySource("svn", {"7": b"svn"})
    a = _sources(zip_, {"a": "7"}, cache)
    b = _sources(svn, {"a": "7"}, cache)
    assert a.reader.like(Size).get(a, ["a"]) == {"a": {"n": 9, "path": "a"}}
    assert b.reader.like(Size).get(b, ["a"]) == {"a": {"n": 3, "path": "a"}}
    assert svn.asked == [["7"]]  # not answered by the zip source's row
    assert len(cache.rows) == 2


def test_the_sqlite_cache_is_the_default_and_keeps_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    src_obj = MemorySource("mem", {"i": b"abcd"})
    src = _sources(src_obj, {"a": "i"})
    assert isinstance(src.reader.cache, SqliteCache)
    got = src.reader.like(Size).get(src, ["a"])
    assert got == {"a": {"n": 4, "path": "a"}} and len(src_obj.asked) == 1
    again = _sources(src_obj, {"a": "i"})
    assert again.reader.like(Size).get(again, ["a"]) == got and len(src_obj.asked) == 1


def test_materialize_writes_files_through_the_source(tmp_path):
    src = MemorySource("mem", {"1": b"hello\n", "2": b"#!/bin/sh\n"})
    dest = tmp_path / "tree"
    src.materialize({"a/b.txt": "1", "run.sh": "2"}, dest, {"run.sh": "100755"})
    assert (dest / "a/b.txt").read_bytes() == b"hello\n"
    assert (dest / "run.sh").read_bytes() == b"#!/bin/sh\n"
    assert len(src.asked) == 1 and set(src.asked[0]) == {"1", "2"}
