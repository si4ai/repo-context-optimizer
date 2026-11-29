"""A parse coordinator for leftover uncached files (card 1373).

Per-file extract is pure: a worker takes one file's bytes and returns its
nodes. The coordinator owns the frontier, the done set, and the merge in
sorted path order, so 1, 4 and 8 workers produce the same bytes.
Worker count follows how many files are not yet in the facts store, and
drops to none when the store is warm. RCO_WORKERS caps or sets the count
(0 or 1 means in-process); a value that is not a whole number is a usage
error (exit 2).
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from collections.abc import Callable, Sequence
from typing import TypeVar

from rco.core.output import UsageError

T = TypeVar("T")
U = TypeVar("U")

# below this many uncached files, a process pool costs more than it saves
_MIN_FOR_POOL = 32


def worker_count(uncached: int) -> int:
    """
    Extra worker processes to start. 0 means run in this process.
    """
    if uncached <= 0:
        return 0
    raw = os.environ.get("RCO_WORKERS")
    if raw is not None and raw != "":
        try:
            n = int(raw)
        except ValueError:
            raise UsageError(f"RCO_WORKERS must be a whole number, not {raw!r}") from None
        if n <= 1:
            return 0
        return n
    if uncached < _MIN_FOR_POOL:
        return 0
    cpu = os.cpu_count() or 1
    return min(8, cpu, uncached)


def run_jobs(fn: Callable[[T], U], items: Sequence[T], workers: int,
             chunksize: int | None = None) -> list[U]:
    """Apply fn to each item, returning results in the same order as items."""
    if not items:
        return []
    if workers <= 0:
        return [fn(x) for x in items]
    import multiprocessing
    ctx = multiprocessing.get_context("spawn")
    n = len(items)
    size = chunksize if chunksize is not None else max(1, n // (workers * 4))
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        return list(pool.map(fn, items, chunksize=size))
