"""ranking of the files a `rco map --for` imports, by distance from the --for files (split from core/pack.py, card 1619)."""
from __future__ import annotations

from typing import Sequence


def _dir_distance(a: str, b: str) -> int:
    """How many steps apart the directories of two repo paths are in the directory tree."""
    da, db = a.split("/")[:-1], b.split("/")[:-1]
    common = 0
    for x, y in zip(da, db):
        if x != y:
            break
        common += 1
    return (len(da) - common) + (len(db) - common)


def rank_imports(for_paths: Sequence[str], graph: dict[str, tuple[str, ...]]) -> list[str]:
    """Files the --for files import (one hop), nearest first; the --for files are left out.

    A file is nearer when more --for files import it, then when its directory is
    closer to the nearest importing --for file, then by path, so the list is deterministic.
    """
    fps = set(for_paths)
    by: dict[str, list[str]] = {}
    for f in sorted(fps):
        for t in graph.get(f, ()):
            if t not in fps:
                by.setdefault(t, []).append(f)
    return sorted(by, key=lambda t: (-len(by[t]), min(_dir_distance(f, t) for f in by[t]), t))


def _is_test_module(mid: str) -> bool:
    """A module whose id has a `test` or `tests` path component."""
    return any(part in {"test", "tests"} for part in mid.split("/"))


def _hop_key(mid: str) -> tuple[bool, str]:
    """Non-test modules first, then by id, so the list is deterministic."""
    return (_is_test_module(mid), mid)
