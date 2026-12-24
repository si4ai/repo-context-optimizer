"""warm model and artifact cache for repeated rco invocations.

long-lived processes (such as the rco MCP server, batch concept evaluation,
or repeated library calls) pay a cold-start penalty whenever a model or large
JSON artifact is loaded from disk or initialized from scratch on every call.

ModelCache keeps loaded models keyed by (name, revision, device, dtype) with:
- per-key locking so concurrent callers load a given model at most once
  while distinct keys can warm in parallel,
- bounded LRU eviction so memory stays capped, and
- hit/load/timing stats for benchmarking and diagnostics.
"""
from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence, TypeVar

from rco.core import reader

T = TypeVar("T")


class _KeyLock:
    """a per-key lock plus the number of callers holding or waiting on it (guarded by _guard)."""

    __slots__ = ("lock", "refs")

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.refs = 0


@dataclass(frozen=True)
class ModelKey:
    """normalized identity for a cached model or artifact."""

    name: str
    revision: str = ""
    device: str = "cpu"
    dtype: str = "float32"

    def normalized(self) -> "ModelKey":
        return ModelKey(
            name=self.name.strip(),
            revision=self.revision.strip(),
            device=self.device.strip().lower() or "cpu",
            dtype=self.dtype.strip().lower() or "float32",
        )


@dataclass(frozen=True)
class WarmStats:
    """cache statistics for diagnostics and perf tests."""

    loads: int
    hits: int
    evictions: int
    warm_ms: float
    loaded_keys: tuple[ModelKey, ...]


class ModelCache:
    """bounded LRU cache for warm models and parsed artifacts."""

    def __init__(self, max_models: int = 8) -> None:
        if max_models < 1:
            raise ValueError(f"max_models must be >= 1 (got {max_models})")
        self._max_models = max_models
        self._guard = threading.Lock()
        self._entries: OrderedDict[ModelKey, Any] = OrderedDict()
        # per-key locks are reference counted: a lock stays in the table while any caller
        # holds or waits on it, so LRU eviction never swaps in a second lock for the same key
        self._key_locks: dict[ModelKey, _KeyLock] = {}
        self._loads = 0
        self._hits = 0
        self._evictions = 0
        self._warm_ms = 0.0

    def _lock_for(self, key: ModelKey) -> "_KeyLock":
        """the key's lock entry, created if missing, with this caller's reference counted."""
        with self._guard:
            entry = self._key_locks.get(key)
            if entry is None:
                entry = _KeyLock()
                self._key_locks[key] = entry
            entry.refs += 1
            return entry

    def _release_lock(self, key: ModelKey, entry: "_KeyLock") -> None:
        """drop this caller's reference; forget the entry once nobody uses it and it is not warm."""
        with self._guard:
            entry.refs -= 1
            self._forget_idle_lock(key)

    def _forget_idle_lock(self, key: ModelKey) -> None:
        """under _guard: remove the key's lock entry only when unreferenced and not cached."""
        entry = self._key_locks.get(key)
        if entry is not None and entry.refs == 0 and key not in self._entries:
            del self._key_locks[key]

    def contains(self, key: ModelKey) -> bool:
        """return True if key is currently warm in the cache."""
        norm = key.normalized()
        with self._guard:
            return norm in self._entries

    def get_or_load(self, key: ModelKey, loader: Callable[[], T]) -> T:
        """return the warm model for key, or call loader() once under a per-key lock."""
        norm = key.normalized()
        with self._guard:
            if norm in self._entries:
                self._entries.move_to_end(norm)
                self._hits += 1
                return self._entries[norm]

        entry = self._lock_for(norm)
        try:
            return self._load_under(norm, entry, loader)
        finally:
            self._release_lock(norm, entry)

    def _load_under(self, norm: ModelKey, entry: "_KeyLock", loader: Callable[[], T]) -> T:
        with entry.lock:
            with self._guard:
                if norm in self._entries:
                    self._entries.move_to_end(norm)
                    self._hits += 1
                    return self._entries[norm]

            t0 = time.perf_counter()
            model = loader()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            with self._guard:
                self._entries[norm] = model
                self._entries.move_to_end(norm)
                self._loads += 1
                self._warm_ms += elapsed_ms
                while len(self._entries) > self._max_models:
                    evicted_key, _ = self._entries.popitem(last=False)
                    self._evictions += 1
                    self._forget_idle_lock(evicted_key)
            return model

    def warm(self, key: ModelKey, loader: Callable[[], Any]) -> float:
        """ensure key is loaded; return load duration in ms (0.0 on warm hit)."""
        norm = key.normalized()
        with self._guard:
            if norm in self._entries:
                self._entries.move_to_end(norm)
                self._hits += 1
                return 0.0
        t0 = time.perf_counter()
        self.get_or_load(norm, loader)
        return (time.perf_counter() - t0) * 1000.0

    def preload(self, specs: Sequence[tuple[ModelKey, Callable[[], Any]]]) -> dict[ModelKey, float]:
        """warm a sequence of (ModelKey, loader) pairs; returns per-key warm ms."""
        timings: dict[ModelKey, float] = {}
        for key, loader in specs:
            norm = key.normalized()
            timings[norm] = self.warm(norm, loader)
        return timings

    def evict(self, key: ModelKey) -> bool:
        """remove a single key from the cache; returns True if it was present."""
        norm = key.normalized()
        with self._guard:
            removed = self._entries.pop(norm, None) is not None
            self._forget_idle_lock(norm)
            return removed

    def clear(self) -> None:
        """drop all cached models and reset counters."""
        with self._guard:
            self._entries.clear()
            for key in list(self._key_locks):
                self._forget_idle_lock(key)
            self._loads = 0
            self._hits = 0
            self._evictions = 0
            self._warm_ms = 0.0

    def stats(self) -> WarmStats:
        """snapshot of loads, hits, evictions, total warm time, and loaded keys."""
        with self._guard:
            return WarmStats(
                loads=self._loads,
                hits=self._hits,
                evictions=self._evictions,
                warm_ms=round(self._warm_ms, 3),
                loaded_keys=tuple(self._entries.keys()),
            )


_DEFAULT_CACHE = ModelCache(max_models=8)


def default_model_cache() -> ModelCache:
    """process-wide default ModelCache shared by warm helpers."""
    return _DEFAULT_CACHE


def warm_model(key: ModelKey, loader: Callable[[], Any], cache: ModelCache | None = None) -> float:
    """warm a single model in the default (or given) ModelCache."""
    return (cache or _DEFAULT_CACHE).warm(key, loader)


def preload_models(
    specs: Sequence[tuple[ModelKey, Callable[[], Any]]],
    cache: ModelCache | None = None,
) -> dict[ModelKey, float]:
    """warm multiple models in the default (or given) ModelCache."""
    return (cache or _DEFAULT_CACHE).preload(specs)


def get_or_load(key: ModelKey, loader: Callable[[], T], cache: ModelCache | None = None) -> T:
    """fetch a warm model or load it once in the default (or given) ModelCache."""
    return (cache or _DEFAULT_CACHE).get_or_load(key, loader)


def load_json_artifact(path: Path, cache: ModelCache | None = None) -> Any:
    """load and cache a JSON model or score artifact keyed by path, mtime_ns, and size.

    Re-reads automatically if the file changes on disk; avoids re-parsing on
    repeated invocations in the same process.
    """
    resolved = path.resolve()
    st = resolved.stat()
    key = ModelKey(
        name=str(resolved),
        revision=f"{st.st_mtime_ns}:{st.st_size}",
        device="disk",
        dtype="json",
    )
    return get_or_load(
        key,
        lambda: json.loads(reader.read_file(resolved)),
        cache=cache,
    )
