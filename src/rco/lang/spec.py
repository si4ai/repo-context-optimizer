"""The interfaces of the per-language algorithms, and the spec that bundles them (card 1372).

A command never branches on a language name: it asks rco.registry for the
Language spec of a file and calls the algorithm it needs. Which commands use
which interface:

- tree, map, pack, replay: `extractor` (code contracts) and `fn_words`;
- forest, pack, affected, impact, replay: `index` and `edges` (import edges),
  with `manifests` and `manifest_suffixes` as the files `index` reads;
- affected: `is_test` and `build_files`;
- prose (call graph): `decls` and `calls`;
- refs: `member_sep`, `package_scope` and `paren_decl`.

Every algorithm is deterministic: its output depends only on the repo's
files (and, through rco.registry, rco.toml).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import ClassVar, Mapping, Protocol

from rco.lang.facts import RepoFacts
from rco.core.model import Node, SourceFile


class Extractor(Protocol):
    """Code contract of one file: SRCMODULE (or other) nodes, bodies dropped."""

    name: ClassVar[str]
    version: ClassVar[str]

    def claims(self, path: str) -> bool: ...

    def extract(self, src: SourceFile) -> list[Node]: ...


class FactIndex(Protocol):
    """What the edge rule needs beyond one file: RepoFacts fields by name."""

    def __call__(self, paths: frozenset[str], sources: Mapping[str, bytes]) -> Mapping[str, object]: ...


class EdgeRule(Protocol):
    """In-repo paths one file imports (the file itself may be among them)."""

    def __call__(self, path: str, text: str, f: RepoFacts) -> set[str]: ...


class TestRule(Protocol):
    """Is the file at these path parts a test (README "rco affected")?"""

    def __call__(self, parts: list[str]) -> bool: ...


class CallRule(Protocol):
    """Bare names a function body calls (best effort, the body's code mask)."""

    def __call__(self, body: str) -> set[str]: ...


def default_calls(body: str) -> set[str]:
    """`name(` and `name::<T>(`: a call in every C-like language."""
    return set(re.findall(r"([A-Za-z_$][\w$]*)\s*(?:::<[^>]*>)?\s*\(", body))


def never(parts: list[str]) -> bool:
    return False


@dataclass(frozen=True)
class Language:
    """Every algorithm rco runs for one language; today's are the only entries."""

    name: str  # the lang id scan() and lang_of() use
    exts: tuple[str, ...]  # file suffixes, with the dot
    extractor: Extractor
    index: FactIndex
    edges: EdgeRule
    manifests: tuple[str, ...] = ()  # file names index reads
    manifest_suffixes: tuple[str, ...] = ()  # file suffixes index reads
    is_test: TestRule = never
    build_files: tuple[str, ...] | None = None  # None: the language has no build manifest
    decls: tuple[str, ...] = ()  # declaration shapes for the call graph; {n} is the name
    calls: CallRule = default_calls
    fn_words: Mapping[str, str] = field(default_factory=dict)  # SRCMODULE lang attr -> word before a function
    member_sep: str = r"\."  # what joins a receiver and a member name
    package_scope: bool = False  # importers write pkg.Name; files of one directory see each other
    paren_decl: bool = False  # `name()` at the start of a line declares name
