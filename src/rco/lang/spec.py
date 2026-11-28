"""The interfaces of the per-language algorithms, and the spec that bundles them (card 1372).

A command never branches on a language name: it asks rco.registry for the
Language spec of a file and calls the algorithm it needs. Which commands use
which interface:

- tree, map, pack, replay: `extractor` (code contracts) and `fn_words`;
- forest, pack, affected, impact, replay: `index` and `edges` or
  `byte_edges` (import edges, through `file_edges`), with `manifests` and
  `manifest_suffixes` as the files `index` reads;
- modules: `root_manifests` (a package.json or Cargo.toml directory is a module);
- forest: `entry_points` and `side_files` (files outside the code that rule
  reads);
- affected: `is_test` and `build_files`;
- prose (call graph): `decls` and `calls`;
- refs: `member_sep`, `package_scope`, `paren_decl` and `nocase_exts`;
- refs, prose and the replay meter: `dotted` languages resolve names by
  dotted module path (`module_name`, `module_index`, `package_of`).

Every algorithm is deterministic: its output depends only on the repo's
files (and, through rco.registry, rco.toml).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, ClassVar, Mapping, Protocol, Sequence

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


class ByteEdgeRule(Protocol):
    """In-repo paths one file imports, read from its bytes; local also tries the file's directory."""

    def __call__(self, path: str, data: bytes, f: RepoFacts, local: bool = False) -> tuple[str, ...]: ...


class EntryRule(Protocol):
    """Module id -> entry point names, from the module's files and the side files."""

    def __call__(self, paths: Sequence[str], sources: Mapping[str, bytes],
                 owner: Mapping[str, str]) -> dict[str, set[str]]: ...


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
    edges: EdgeRule | None = None  # from the decoded text; or byte_edges
    byte_edges: ByteEdgeRule | None = None  # from the bytes (the parser reads the encoding)
    extractors: tuple[Extractor, ...] = ()  # more extractors for the same files (frameworks)
    manifests: tuple[str, ...] = ()  # file names index reads
    manifest_suffixes: tuple[str, ...] = ()  # file suffixes index reads
    root_manifests: tuple[str, ...] = ()  # manifests whose directory is a module of this language's files
    is_test: TestRule = never
    build_files: tuple[str, ...] | None = None  # None: the language has no build manifest
    decls: tuple[str, ...] = ()  # declaration shapes for the call graph; {n} is the name
    calls: CallRule = default_calls
    fn_words: Mapping[str, str] = field(default_factory=dict)  # SRCMODULE lang attr -> word before a function
    member_sep: str = r"\."  # what joins a receiver and a member name
    package_scope: bool = False  # importers write pkg.Name; files of one directory see each other
    paren_decl: bool = False  # `name()` at the start of a line declares name
    nocase_exts: tuple[str, ...] = ()  # suffixes whose names match without case
    entry_points: EntryRule | None = None
    side_files: tuple[str, ...] = ()  # repo paths outside the code that entry_points read
    dotted: bool = False  # imports and references resolve by dotted module path
    module_name: Callable[[str], str] | None = None  # path -> dotted module name
    module_index: Callable[[Sequence[str]], dict[str, str]] | None = None  # dotted name -> path
    package_of: Callable[[str], list[str]] | None = None  # the package a file's relative imports start in

    def file_edges(self, path: str, data: bytes, f: RepoFacts, local: bool = False) -> tuple[str, ...]:
        """In-repo paths the file imports, sorted, itself excluded."""
        if self.byte_edges is not None:
            return self.byte_edges(path, data, f, local)
        got = self.edges(path, data.decode("utf-8-sig", errors="replace"), f)
        got.discard(path)
        return tuple(sorted(got))
