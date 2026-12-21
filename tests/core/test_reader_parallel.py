"""Tests for adaptive parallel source reads and view builds (card 1600)."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Mapping, Sequence

from rco.core import fixture, gitread, memo
from rco.core.reader import AbstractCache, AbstractSource, BaseReader, GitSource, ReadProfile
from rco.core.sources import Sources


class _MemCache(AbstractCache):
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], bytes] = {}
        self.threads: list[int] = []

    def get(self, view: str, keys: Sequence[str]) -> dict[str, bytes]:
        self.threads.append(threading.get_ident())
        return {k: self.rows[(view, k)] for k in keys if (view, k) in self.rows}

    def put(self, view: str, items: Mapping[str, bytes]) -> None:
        self.threads.append(threading.get_ident())
        for k, v in items.items():
            self.rows.setdefault((view, k), v)


class _LatencySource(AbstractSource):
    kind = "latency"

    def __init__(self, blobs: dict[str, bytes], delay_s: float, profile: ReadProfile) -> None:
        self._blobs = blobs
        self._delay_s = delay_s
        self.read_profile = profile
        self._lock = threading.Lock()
        self.read_ids: list[str] = []
        self.read_threads: set[int] = set()

    def read(self, ids: Sequence[str]) -> dict[str, bytes]:
        with self._lock:
            self.read_ids.extend(ids)
            self.read_threads.add(threading.get_ident())
        out: dict[str, bytes] = {}
        for oid in ids:
            if self._delay_s:
                time.sleep(self._delay_s)
            out[oid] = self._blobs[oid]
        return out


def test_read_profile_defaults_and_chunking():
    default = ReadProfile()
    assert default.mode == "batch"
    assert default.max_workers == 1
    assert default.read_workers(1000) == 1
    assert default.build_workers(1000) == 1
    assert default.chunks(["a", "b", "c"]) == [["a", "b", "c"]]

    prof = ReadProfile(mode="per_object", max_workers=4, read_threshold=8, chunk_size=3, build_threshold=8)
    assert prof.read_workers(7) == 1
    assert prof.read_workers(8) == 3
    assert prof.read_workers(20) == 4
    chunks = prof.chunks([f"id{i}" for i in range(10)])
    assert chunks == [["id0", "id1", "id2"], ["id3", "id4", "id5"], ["id6", "id7", "id8"], ["id9"]]
    assert prof.build_workers(7) == 1
    assert prof.build_workers(8) == 4


def test_per_object_source_parallel_read_is_faster_deterministic_and_deduped():
    blobs = {f"b{i:03d}": f"payload-{i}".encode() for i in range(32)}
    ids = list(blobs.keys())

    seq_src = _LatencySource(blobs, 0.004, ReadProfile(mode="per_object", max_workers=1, read_threshold=8))
    par_src = _LatencySource(blobs, 0.004, ReadProfile(mode="per_object", max_workers=4, read_threshold=8, chunk_size=4))

    t0 = time.perf_counter()
    seq_out = BaseReader(seq_src, _MemCache()).read(ids + ids[:5])  # includes duplicates
    t_seq = time.perf_counter() - t0

    t0 = time.perf_counter()
    par_out = BaseReader(par_src, _MemCache()).read(ids + ids[:5])  # includes duplicates
    t_par = time.perf_counter() - t0

    assert seq_out == par_out
    assert list(seq_out.keys()) == list(par_out.keys()) == ids
    # Zero duplicate reads on both paths
    assert len(seq_src.read_ids) == len(set(seq_src.read_ids)) == len(ids)
    assert len(par_src.read_ids) == len(set(par_src.read_ids)) == len(ids)
    assert len(par_src.read_threads) > 1
    assert t_par < t_seq * 0.7, f"expected parallel speedup: seq={t_seq:.3f}s par={t_par:.3f}s"


def test_views_keeps_cache_single_threaded_and_output_deterministic():
    blobs = {f"b{i:03d}": f"val-{i}".encode() for i in range(40)}
    prof = ReadProfile(mode="per_object", max_workers=4, read_threshold=8, chunk_size=5, build_threshold=8)
    src = _LatencySource(blobs, 0.001, prof)
    cache = _MemCache()
    reader = BaseReader(src, cache)
    main_tid = threading.get_ident()
    build_threads: set[int] = set()
    lock = threading.Lock()
    fetched: dict[str, bytes] = {}

    def prefetch(miss: list[str]) -> None:
        fetched.update(reader.read(miss))

    def build(oid: str) -> dict:
        with lock:
            build_threads.add(threading.get_ident())
        return {"id": oid, "len": len(fetched[oid])}

    parts = {oid: [oid, "1"] for oid in blobs}
    got = reader.views("demo_view", parts, build, prefetch=prefetch)
    assert list(got.keys()) == list(blobs.keys())
    assert all(got[oid] == {"id": oid, "len": len(blobs[oid])} for oid in blobs)
    # AbstractCache get/put ran strictly on the caller (main) thread
    assert cache.threads and all(t == main_tid for t in cache.threads)
    # Zero duplicate source reads
    assert len(src.read_ids) == len(set(src.read_ids)) == len(blobs)
    # Warm call reads nothing from source
    src.read_ids.clear()
    got2 = reader.views("demo_view", parts, build, prefetch=prefetch)
    assert got2 == got
    assert src.read_ids == []


def test_git_source_parallel_reads_zero_duplicates_and_memo_safe(tmp_path: Path):
    files = {f"pkg/m{i:03d}.py": f"def f{i}():\n    return {i}\n" for i in range(300)}
    repo, sha = fixture.make_repo(tmp_path / "repo", files)
    ents = gitread.ls_tree(repo, sha)
    src = GitSource(repo)
    assert src.profile().mode == "batch"
    assert src.profile().read_threshold == 256

    gitread.BLOB_READS.clear()
    with memo.scope():
        s = Sources(repo, ents, BaseReader(src))
        s.fetch([e.path for e in ents])
        # Repeat fetch in same memo scope reads zero blobs
        count_after_first = len(gitread.BLOB_READS)
        s2 = Sources(repo, ents, BaseReader(src))
        s2.fetch([e.path for e in ents])
        assert len(gitread.BLOB_READS) == count_after_first
    assert len(gitread.BLOB_READS) == len(set(gitread.BLOB_READS)) == len(ents)
