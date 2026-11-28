"""Import edges of one file in any language (Forest; README "depends-on and used-by").

Each language's rule (rco.lang.<language>.edges, picked through
rco.registry) reads one file's bytes at a SHA and returns the in-repo paths
it imports. Only edges that resolve to a file in the repo count; packages
from a registry, the standard library and anything computed at run time are
ignored. Comments and strings are masked first (rco.lang.engine), so a
commented-out import adds no edge. Each language's package docstring says
what its rule reads.
"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Mapping

from rco.lang.facts import RepoFacts
from rco.registry import LANGUAGES, lang_of, pick

MANIFEST_NAMES = tuple(n for lang in LANGUAGES for n in lang.manifests)
MANIFEST_SUFFIXES = tuple(s for lang in LANGUAGES for s in lang.manifest_suffixes)


def is_manifest(path: str) -> bool:
    """A manifest the edge rules read: a named file, or one with a project suffix (.csproj)."""
    name = PurePosixPath(path).name
    return name in MANIFEST_NAMES or name.endswith(MANIFEST_SUFFIXES)


def repo_facts(paths: frozenset[str], sources: Mapping[str, bytes]) -> RepoFacts:
    """Every path, plus what each language's index reads from manifests and sources."""
    fields: dict[str, object] = {}
    for lang in LANGUAGES:
        fields.update(lang.index(paths, sources))
    return RepoFacts(frozenset(paths), **fields)


def file_edges(path: str, data: bytes, f: RepoFacts, local: bool = False) -> tuple[str, ...]:
    """In-repo paths a file imports, sorted, itself excluded; () for a file in no language.

    local also tries an unresolved import against the file's own directory,
    as a script or a test run from there sees it (languages that read it).
    """
    lang = lang_of(path)
    if not lang:
        return ()
    return pick(lang).file_edges(path, data, f, local)
