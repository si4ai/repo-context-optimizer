"""Shared package-family helpers: source roots and nearest-hit ties.

Java, Kotlin, C# and PHP resolve a name in a package or namespace. The
language gives the separator and the package path; these helpers do the
work every package language shares. A later language that needs the same
thing should use these instead of copying them.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence

from rco.lang.facts import _common_dirs


def source_root(here: str, pkg: str) -> str:
    """The source root a file at `here` sits in, given its package as a path.

    `src/main/java/a/b` with package `a/b` is `src/main/java`; a file whose
    directory is the package itself has the empty root.
    """
    if here == pkg:
        return ""
    return here[:len(here) - len(pkg) - 1] if pkg and here.endswith("/" + pkg) else here


def pick_nearest(hits: Sequence[str], key: Callable[[str], tuple]) -> list[str]:
    """Several files match one name: the key's minimum wins; a tie keeps every winner, sorted.

    Path order never decides. An empty or single-item list is returned as a list.
    """
    if len(hits) <= 1:
        return list(hits)
    best = min(key(c) for c in hits)
    return sorted(c for c in hits if key(c) == best)


def nearest_dir_key(here: str, own: str = "") -> Callable[[str], tuple]:
    """A pick_nearest key: prefer `own`, then the most path components in common with `here`."""
    def key(c: str) -> tuple:
        return (c != own, -_common_dirs(c, here))
    return key
