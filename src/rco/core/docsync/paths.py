"""Ignore globs, repo directories, and forest module and package path helpers."""
from __future__ import annotations

import fnmatch
from typing import Iterable, Mapping, Sequence

from rco.core.docsync.constants import _CODE_NODE_KINDS, _SKIP_FOREST_PARTS

def _ignored(path: str, globs: Sequence[str]) -> bool:
    """True when path matches any glob (supports trailing /** for directory prefixes)."""
    if not globs:
        return False
    norm_p = path.strip("/")
    for g in globs:
        glob_expr = g.strip("/")
        if not glob_expr:
            continue
        if glob_expr.endswith("/**"):
            prefix = glob_expr[:-3]
            if norm_p == prefix or norm_p.startswith(prefix + "/"):
                return True
        if fnmatch.fnmatch(norm_p, glob_expr):
            return True
    return False


def _repo_dirs(repo_paths: Iterable[str]) -> tuple[set[str], set[str]]:
    """(all directory prefixes, non-hidden top-level directory names) for tracked repo_paths."""
    dirs: set[str] = set()
    tops: set[str] = set()
    for p in repo_paths:
        parts = p.split("/")
        if len(parts) > 1:
            if not parts[0].startswith("."):
                tops.add(parts[0])
            for i in range(1, len(parts)):
                dirs.add("/".join(parts[:i]))
    return dirs, tops


def _is_code_forest_module(entry: Mapping, tree: Mapping | None,
                           ignore: Sequence[str]) -> bool:
    """True when entry is a non-test, non-doc, non-ignored forest module with code nodes."""
    mid = entry.get("id", "")
    if not mid or mid == ".":
        return False
    parts = mid.split("/")
    if any(p.startswith(".") for p in parts):
        return False
    if any(p.lower() in _SKIP_FOREST_PARTS for p in parts):
        return False
    if _ignored(mid, ignore):
        return False
    if tree is None:
        return False
    return any(n.get("kind") in _CODE_NODE_KINDS for n in tree.get("nodes") or ())


def _pkg_rel_paths(paths: Iterable[str]) -> set[str]:
    """Package-relative suffixes for paths under src/<pkg>/... or lib/<pkg>/..."""
    out: set[str] = set()
    for p in paths:
        parts = p.split("/")
        if len(parts) >= 4 and parts[0] in ("src", "lib"):
            out.add("/".join(parts[2:]))
    return out
