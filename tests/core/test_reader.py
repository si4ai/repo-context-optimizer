"""Card 1592: a reader reads content only on a miss and keys every view by backend."""
from __future__ import annotations

import pytest

from rco.core import fixture, gitread
from rco.core.sources import Sources, blob_facts
from rco.core.reader import AbstractCache, AbstractSource, BaseReader, GitSource, SqliteCache


class Counting(AbstractSource):
    """A backend over a dict, as a zip or another version-control system would be."""

    def __init__(self, kind: str, data: dict[str, bytes], cache: AbstractCache | None = None) -> None:
        self.kind = kind
        self.cache = cache
        self.data = data
        self.asked: list[str] = []

    def read(self, ids):
        self.asked.extend(ids)
        return {i: self.data[i] for i in ids}


def _sources(source, files):
    ents = [gitread.Entry(path=p, mode="100644", blob=b) for p, b in files.items()]
    return Sources(BaseReader(source, source.cache), ents)


def test_a_backend_must_say_how_it_reads():
    with pytest.raises(TypeError):
        AbstractSource()  # type: ignore[abstract]


def test_the_git_backend_reads_blobs(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    oid = gitread.ls_tree(root, base)[0].blob
    assert GitSource(root).read([oid]) == {oid: b"x = 1\n"}


def test_a_view_reads_a_miss_once_and_a_hit_returns_the_same_value(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    be = Counting("mem", {"id1": b"abc", "id2": b"de"})
    src = _sources(be, {"a": "id1", "b": "id2"})
    size = lambda p, text: {"n": len(text)}  # noqa: E731
    first = blob_facts("size", src, ["a", "b"], size)
    assert first == {"a": {"n": 3}, "b": {"n": 2}}
    assert sorted(be.asked) == ["id1", "id2"]  # both misses, in one batch
    be.asked.clear()
    again = blob_facts("size", _sources(be, {"a": "id1", "b": "id2"}), ["a", "b"], size)
    assert again == first and be.asked == []  # a hit reads nothing


def test_the_same_content_id_in_two_backends_is_two_cache_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    zip_ = Counting("zip", {"7": b"zip bytes"})
    svn = Counting("svn", {"7": b"svn"})
    size = lambda p, text: {"n": len(text)}  # noqa: E731
    assert blob_facts("size", _sources(zip_, {"a": "7"}), ["a"], size) == {"a": {"n": 9}}
    assert blob_facts("size", _sources(svn, {"a": "7"}), ["a"], size) == {"a": {"n": 3}}
    assert svn.asked == ["7"]  # not answered by the zip backend's row


class DictCache(AbstractCache):
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], bytes] = {}

    def get(self, view, keys):
        return {k: self.rows[(view, k)] for k in keys if (view, k) in self.rows}

    def put(self, view, items):
        for k, v in items.items():
            self.rows.setdefault((view, k), v)


def test_the_cache_is_pluggable_and_the_views_never_name_sql():
    cache = DictCache()
    be = Counting("mem", {"i": b"abcd"}, cache)
    size = lambda p, text: {"n": len(text)}  # noqa: E731
    assert blob_facts("size", _sources(be, {"a": "i"}), ["a"], size) == {"a": {"n": 4}}
    assert len(cache.rows) == 1 and be.asked == ["i"]
    be.asked.clear()
    assert blob_facts("size", _sources(be, {"a": "i"}), ["a"], size) == {"a": {"n": 4}} and be.asked == []


class Size(BaseReader):
    """A view defines only its name, version and build."""

    name = "size"
    version = "7"

    def build(self, path, data, **ctx):
        return {"n": len(data), "path": path}


def test_a_view_subclass_defines_only_a_name_a_version_and_a_build(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    be = Counting("mem", {"i": b"abcd"})
    src = _sources(be, {"a": "i"})
    got = src.reader.like(Size).get(src, ["a"])
    assert got == {"a": {"n": 4, "path": "a"}} and be.asked == ["i"]
    be.asked.clear()
    assert src.reader.like(Size).get(_sources(be, {"a": "i"}), ["a"]) == got and be.asked == []  # a hit
    Size.version = "8"  # a new version is a new row: stale rows are never read
    try:
        assert _sources(be, {"a": "i"}).reader.like(Size).get(_sources(be, {"a": "i"}), ["a"]) == got
        assert be.asked == ["i"]
    finally:
        Size.version = "7"
