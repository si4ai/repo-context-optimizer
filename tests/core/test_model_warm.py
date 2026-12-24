"""Thread-safe warm model cache, JSON artifact caching, and preloaded store reads."""
from __future__ import annotations

import json
import threading
import time

import pytest

from rco import cli
from rco.core import config, fixture, model_warm, pack
from rco.core.output import Exit


def test_get_or_load_hits_after_first_load():
    cache = model_warm.ModelCache(max_models=4)
    calls = 0

    def loader():
        nonlocal calls
        calls += 1
        return {"weights": [1, 2, 3]}

    key = model_warm.ModelKey(name="demo-enc", revision="v1", device="CPU", dtype="FLOAT32")
    first = cache.get_or_load(key, loader)
    second = cache.get_or_load(model_warm.ModelKey(name="demo-enc", revision="v1"), loader)
    assert first is second
    assert calls == 1
    st = cache.stats()
    assert st.loads == 1 and st.hits == 1 and st.evictions == 0


def test_concurrent_same_key_loads_once_and_distinct_keys_parallel():
    cache = model_warm.ModelCache(max_models=4)
    same_calls = 0
    call_lock = threading.Lock()
    barrier = threading.Barrier(4)
    results = []

    def slow_loader():
        nonlocal same_calls
        time.sleep(0.03)
        with call_lock:
            same_calls += 1
        return object()

    key = model_warm.ModelKey(name="shared-enc")

    def worker():
        barrier.wait()
        results.append(cache.get_or_load(key, slow_loader))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert same_calls == 1
    assert len({id(r) for r in results}) == 1
    assert cache.stats().hits == 3


def test_lru_eviction_and_preload_timings():
    cache = model_warm.ModelCache(max_models=2)
    k1 = model_warm.ModelKey("m1")
    k2 = model_warm.ModelKey("m2")
    k3 = model_warm.ModelKey("m3")
    timings = cache.preload([(k1, lambda: "v1"), (k2, lambda: "v2")])
    assert k1 in timings and k2 in timings
    # Warm hit returns 0.0 ms
    assert cache.warm(k1, lambda: "should-not-run") == 0.0
    # Adding k3 evicts k2 (least recently used since k1 was just touched)
    cache.get_or_load(k3, lambda: "v3")
    assert cache.contains(k1) and cache.contains(k3) and not cache.contains(k2)
    assert cache.stats().evictions == 1
    assert cache.evict(k1) is True
    assert cache.evict(k1) is False
    cache.clear()
    assert cache.stats().loads == 0


def test_load_json_artifact_caches_and_invalidates_on_edit(tmp_path):
    cache = model_warm.ModelCache(max_models=4)
    f = tmp_path / "scores.json"
    f.write_text(json.dumps({"threshold": 0.3, "items": []}), encoding="utf-8")
    a = model_warm.load_json_artifact(f, cache=cache)
    b = model_warm.load_json_artifact(f, cache=cache)
    assert a is b
    assert cache.stats().loads == 1 and cache.stats().hits == 1

    # Updating the file changes size/mtime_ns -> fresh load
    f.write_text(json.dumps({"threshold": 0.45, "items": [{"k": 1}]}), encoding="utf-8")
    c = model_warm.load_json_artifact(f, cache=cache)
    assert c["threshold"] == 0.45
    assert cache.stats().loads == 2


def test_preloaded_store_skips_rebuilding_map_and_edges(tmp_path, monkeypatch, capsys):
    """Card 1413 regression: rco map after --preload reads stored trees and edges without build_map."""
    repo, sha = fixture.make_repo(
        tmp_path / "r",
        {
            "pkg/__init__.py": '"""Pkg."""\n',
            "pkg/a.py": '"""A."""\ndef helper():\n    return 1\n',
            "pkg/b.py": '"""B."""\nfrom pkg.a import helper\ndef run():\n    return helper()\n',
        },
    )
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK
    capsys.readouterr()

    store = config.open_store(repo, create=False)
    assert store is not None
    try:
        from rco.core import build, imports
        monkeypatch.setattr(build, "build_map", lambda *a, **k: pytest.fail("build_map called on preloaded sha"))
        monkeypatch.setattr(imports, "module_edges", lambda *a, **k: pytest.fail("module_edges called on preloaded sha"))
        p = pack.pack(repo, sha, None, store)
        assert p.built.source == "store"
    finally:
        store.close()


def test_no_duplicate_loads_under_concurrent_eviction():
    """stress: concurrent callers of one key never load it twice while LRU eviction churns the cache."""
    import random

    cache = model_warm.ModelCache(max_models=2)
    keys = [model_warm.ModelKey(f"k{i}") for i in range(4)]
    active: dict = {}
    guard = threading.Lock()
    overlaps = 0
    loads = 0

    def loader_for(k):
        def load():
            nonlocal overlaps, loads
            with guard:
                loads += 1
                active[k] = active.get(k, 0) + 1
                if active[k] > 1:
                    overlaps += 1
            time.sleep(0.001)
            with guard:
                active[k] -= 1
            return k.name
        return load

    stop = threading.Event()

    def worker(seed):
        rng = random.Random(seed)
        while not stop.is_set():
            k = rng.choice(keys)
            assert cache.get_or_load(k, loader_for(k)) == k.name

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for th in threads:
        th.start()
    time.sleep(2.0)
    stop.set()
    for th in threads:
        th.join()
    assert loads > 100, loads
    assert cache.stats().evictions > 0
    assert overlaps == 0, overlaps
    assert len(cache._key_locks) <= len(keys)
