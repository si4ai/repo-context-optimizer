"""The interfaces of the per-language algorithms, and the spec that bundles them (card 1372).

A command never branches on a language name: it asks rco.registry for the
Language spec of a file and calls the algorithm it needs. Which commands use
which interface:

- tree, map, pack, replay: `extractor` (code contracts) and `fn_words`;
- forest, pack, affected, impact, replay: `index` and `edges` or
  `byte_edges` (import edges, through `file_edges`), with `manifests` and
  `manifest_suffixes` as the files `index` reads;
- map --imports: `externals` or `byte_externals` (the normalized external imports, through
  `file_externals`, reading the same scan as `edges`);
- modules: `root_manifests` (a package.json or Cargo.toml directory is a module);
- forest: `entry_points` and `side_files` (files outside the code that rule
  reads);
- affected: `is_test`, `build_files` and `ci_infra`;
- tests, function level: `test_fns`;
- doc links: `doc_comments` (the doc comment markers backtick names are read from);
- lang_of: `names` (file name globs, Docker), then `exts`;
- tests --record / --passed: `test_env` (what the environment digest reads, rco.ci.env);
- prose (call graph): `decls` and `calls`;
- refs: `member_sep`, `package_scope`, `paren_decl` and `nocase_exts`;
- rco tests, data files read by glob: `bare_globs`;
- refs, prose and the replay meter: `dotted` languages resolve names by
  dotted module path (`module_name`, `module_index`, `package_of`).

Every algorithm is deterministic: its output depends only on the repo's
files (and, through rco.registry, rco.toml).
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Callable, ClassVar, Mapping, Protocol, Sequence

from rco.lang.doccomments import DocStyle
from rco.lang.testfns import TestFns

from rco.core import textio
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


class ExternalRule(Protocol):
    """Normalized names of what one file imports from outside the repo (card 1623): a package,
    a crate, a module or a namespace head, from the same scanned code its edge rule reads."""

    def __call__(self, path: str, text: str, f: RepoFacts) -> set[str]: ...


class ByteExternalRule(Protocol):
    """ExternalRule for a language whose parser reads the bytes (Python)."""

    def __call__(self, path: str, data: bytes, f: RepoFacts) -> set[str]: ...


class EntryRule(Protocol):
    """Module id -> entry point names, from the module's files and the side files."""

    def __call__(self, paths: Sequence[str], sources: Mapping[str, bytes],
                 owner: Mapping[str, str]) -> dict[str, set[str]]: ...


class TestRule(Protocol):
    """Is the file at these path parts a test (README "rco tests")?"""

    def __call__(self, parts: list[str]) -> bool: ...


class CallRule(Protocol):
    """Bare names a function body calls (best effort, the body's code mask)."""

    def __call__(self, body: str) -> set[str]: ...


def default_calls(body: str) -> set[str]:
    """`name(` and `name::<T>(`: a call in every C-like language."""
    return set(re.findall(r"([A-Za-z_$][\w$]*)\s*(?:::<[^>]*>)?\s*\(", body))


def never(parts: list[str]) -> bool:
    return False


def matches_test(parts: list[str], patterns: tuple[str, ...]) -> bool:
    """True when a path's parts match any is_test pattern (data, not a per-language function).

    Patterns are `kind:value`:
    - `name:GLOB` - the basename matches the glob
    - `stemprefix:S` / `stemsuffix:S` - the basename without its last suffix
    - `dir:NAME` / `dirci:NAME` - a directory component equals NAME (dirci: without case)
    - `dirsuffix:S` - a directory component ends with S
    - `dirsuffix+:S` - ends with S and is not exactly S
    - `parent:NAME` - the immediate parent directory is NAME
    - `dotpart:N:VAL` - `name.split(".")[N]` is VAL, and the name has more than two parts
    """
    if not parts or not patterns:
        return False
    name, dirs = parts[-1], parts[:-1]
    parent = dirs[-1] if dirs else ""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    dots = name.split(".")
    for pat in patterns:
        kind, _, rest = pat.partition(":")
        if kind == "name" and fnmatch.fnmatch(name, rest):
            return True
        if kind == "stemprefix" and stem.startswith(rest):
            return True
        if kind == "stemsuffix" and stem.endswith(rest):
            return True
        if kind == "dir" and rest in dirs:
            return True
        if kind == "dirci" and rest.lower() in {d.lower() for d in dirs}:
            return True
        if kind == "dirsuffix" and any(d.endswith(rest) for d in dirs):
            return True
        if kind == "dirsuffix+" and any(d.endswith(rest) and d != rest for d in dirs):
            return True
        if kind == "parent" and parent == rest:
            return True
        if kind == "dotpart":
            idx_s, _, val = rest.partition(":")
            idx = int(idx_s)
            if len(dots) > 2 and -len(dots) <= idx < len(dots) and dots[idx] == val:
                return True
    return False


@dataclass(frozen=True)
class TestPatterns:
    """An is_test rule stored as patterns; Language.is_test stays callable."""

    __test__ = False

    patterns: tuple[str, ...]

    def __call__(self, parts: list[str]) -> bool:
        return matches_test(parts, self.patterns)


@dataclass(frozen=True)
class TestEnv:
    """What a language's tests depend on beyond the git tree (rco.ci.env, card 1422).

    runtime: probes for the toolchain and its implementation (`cmd:ARGV`, the
    output is hashed). locks: lock file names; when one is in the tree, the
    tree already keys the resolved dependencies. installed: probes for the
    resolved set when no lock is in the tree; none means it is not detected
    and a pass record never skips. probe: a function the `probe:LANG`
    component calls with the working tree top and a command runner (argv ->
    stdout and stderr, or None), for a language whose environment one command
    line cannot read; it returns the bytes to hash, or None when not detected.
    projects: for a language whose lock is per project (Gradle, NuGet), a
    function from the tree's paths to its project directories ('' is the
    root): the tree keys the resolved set only when each has one of `locks`
    in it, and one project's lock (or the root's) does not stand in for
    another's; an empty set falls back to a lock at the root.
    installed_probe: a function for the resolved set when no lock keys it, in
    place of `installed`, called with the working tree top, the command runner
    and the tree's paths: a language whose tools exit nonzero for a state that
    is still a state (npm ls on a missing or out-of-range dependency), whose
    set one command does not list (Bundler's vendor/bundle), or whose build
    tool resolves it (Maven, NuGet restore, SwiftPM).
    """

    __test__ = False

    runtime: tuple[str, ...]
    locks: tuple[str, ...] = ()
    installed: tuple[str, ...] = ()
    probe: Callable[..., bytes | None] | None = None
    projects: Callable[[Sequence[str]], set[str]] | None = None
    installed_probe: Callable[..., bytes | None] | None = None


@dataclass(frozen=True)
class Language:
    """Every algorithm rco runs for one language; today's are the only entries."""

    name: str  # the lang id scan() and lang_of() use
    exts: tuple[str, ...]  # file suffixes, with the dot
    extractor: Extractor
    index: FactIndex
    edges: EdgeRule | None = None  # from the decoded text; or byte_edges
    byte_edges: ByteEdgeRule | None = None  # from the bytes (the parser reads the encoding)
    externals: ExternalRule | None = None  # normalized out-of-repo imports, from the decoded text
    byte_externals: ByteExternalRule | None = None  # the same, from the bytes
    extractors: tuple[Extractor, ...] = ()  # more extractors for the same files (frameworks)
    manifests: tuple[str, ...] = ()  # file names index reads
    manifest_suffixes: tuple[str, ...] = ()  # file suffixes index reads
    root_manifests: tuple[str, ...] = ()  # manifests whose directory is a module of this language's files
    is_test: TestRule = never  # TestPatterns(...) or never; affected calls this
    test_fns: TestFns | None = None  # where its test functions are; rco tests narrows a test file to them
    # (path, base bytes, head bytes, the JS/TS function rule) -> (changed script function names,
    # True when the reached JS/TS tests must run whole); components whose code is one part of the file
    script_change: Callable[..., tuple[set[str], bool]] | None = None
    # (path, decoded text) -> the code part of a component, all else blanked; None for a plain source file
    script_text: Callable[[str, str], str] | None = None
    doc_comments: DocStyle | None = None  # the markers of its doc comments; rco.core.doclinks reads names in them
    build_files: tuple[str, ...] | None = None  # None: the language has no build manifest
    test_env: TestEnv | None = None  # None: its tests add nothing to the environment digest
    decls: tuple[str, ...] = ()  # declaration shapes for the call graph; {n} is the name
    calls: CallRule = default_calls
    fn_words: Mapping[str, str] = field(default_factory=dict)  # SRCMODULE lang attr -> word before a function
    member_sep: str = r"\."  # what joins a receiver and a member name
    package_scope: bool = False  # importers write pkg.Name; files of one directory see each other
    paren_decl: bool = False  # `name()` at the start of a line declares name
    nocase_exts: tuple[str, ...] = ()  # suffixes whose names match without case
    bare_globs: bool = False  # a script writes a glob with no quotes (for f in data/*.json)
    entry_points: EntryRule | None = None
    side_files: tuple[str, ...] = ()  # repo paths outside the code that entry_points read
    dotted: bool = False  # imports and references resolve by dotted module path
    module_name: Callable[[str], str] | None = None  # path -> dotted module name
    module_index: Callable[[Sequence[str]], dict[str, str]] | None = None  # dotted name -> path
    package_of: Callable[[str], list[str]] | None = None  # the package a file's relative imports start in
    names: tuple[str, ...] = ()  # file name globs, matched before exts (`Dockerfile`, `compose.yaml`)
    # a regex: when the repo's CI config, top-level Makefile or a test file matches it, a change
    # to one of this language's files selects every test (the tests may run in what it builds)
    ci_infra: str = ""
    # a contract other languages' generated code reads (.proto, .graphql): a change that reaches no
    # file of another language selects every test, since its stubs are built where rco cannot see
    contract: bool = False
    ci_infra_why: str = "the tests may run in the image it builds"  # the run_all reason ci_infra gives

    @property
    def externals_rule(self) -> bool:
        """True when the language has an external-import rule."""
        return self.externals is not None or self.byte_externals is not None

    def file_externals(self, path: str, data: bytes, f: RepoFacts) -> tuple[str, ...]:
        """Sorted normalized names the file imports from outside the repo; () for a language with no rule."""
        if self.byte_externals is not None:
            return tuple(sorted(self.byte_externals(path, data, f)))
        if self.externals is None:
            return ()
        return tuple(sorted(self.externals(path, textio.decode_outside(data, strip_bom=True), f)))

    def file_edges(self, path: str, data: bytes, f: RepoFacts, local: bool = False) -> tuple[str, ...]:
        """In-repo paths the file imports, sorted, itself excluded."""
        if self.byte_edges is not None:
            got = self.byte_edges(path, data, f, local)
        else:
            got = self.edges(path, textio.decode_outside(data, strip_bom=True), f)
            got.discard(path)
            got = tuple(sorted(got))
        from rco.lang.stubs.edges import stub_edges
        extra = stub_edges(path, data, f, got, local)
        return tuple(sorted(extra.union(got))) if extra else tuple(got)
