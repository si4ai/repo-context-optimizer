"""Shared path-family helpers: join a specifier to a directory and pick the first in-repo file.

JS, Go, Rust and shell resolve imports as paths. The language gives the
extensions, index names and package roots as data; these helpers do the
work every path language shares. A later language that needs the same
thing should use these instead of copying them.
"""
from __future__ import annotations

import posixpath
from collections.abc import Sequence

from rco.lang.facts import _norm


def join_dir(here: str, spec: str) -> str | None:
    """Join a (usually relative) specifier to a directory, normalized to a repo path."""
    return _norm(posixpath.join("" if here == "." else here, spec))


def first_in(candidates: Sequence[str], paths: set[str] | frozenset[str]) -> str | None:
    """The first candidate that exists in the repo, or None."""
    return next((c for c in candidates if c in paths), None)


def with_exts(base: str, exts: Sequence[str], index: str | None = "index") -> list[str]:
    """`base`, then `base` plus each extension, then `base/<index>` plus each extension."""
    out = [base] + [base + e for e in exts]
    if index:
        out += [f"{base}/{index}{e}" for e in exts]
    return out
