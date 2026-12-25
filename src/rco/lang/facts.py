"""Repo facts the import edge rules read beyond one file, and the path helpers they share."""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import Callable, Mapping


@dataclass(frozen=True)
class RepoFacts:
    """What edge rules need beyond one file: every path, plus manifest facts."""

    paths: frozenset[str]
    js_packages: Mapping[str, str] = field(default_factory=dict)  # package.json name -> its directory
    js_mains: Mapping[str, str] = field(default_factory=dict)  # package.json name -> its main or module entry, repo path
    js_exports: Mapping[str, tuple[tuple[str, tuple[str, ...]], ...]] = field(
        default_factory=dict)  # package.json name -> its exports map: (subpath key, target repo paths)
    js_imports: Mapping[str, tuple[tuple[str, tuple[str, ...]], ...]] = field(
        default_factory=dict)  # package.json directory -> its imports map: (#key, target repo paths)
    js_aliases: Mapping[str, tuple[str, tuple[tuple[str, tuple[str, ...]], ...]]] = field(
        default_factory=dict)  # tsconfig or jsconfig directory -> (baseUrl directory or "", (paths pattern, targets))
    js_alias_scopes: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] = field(
        default_factory=dict)  # tsconfig directory -> (include globs, exclude globs)
    go_modules: tuple[tuple[str, str], ...] = ()  # (module path, directory), longest first
    rust_crates: Mapping[str, str] = field(default_factory=dict)  # lib crate name (with _) -> its root file
    rust_roots: tuple[str, ...] = ()  # crate src root directories, longest first
    rust_tree: Mapping[str, Mapping[str, str]] = field(default_factory=dict)  # crate root -> module path -> file
    rust_mods: Mapping[str, tuple[str, str]] = field(default_factory=dict)  # .rs path -> (crate root, module path)
    rust_dirs: Mapping[str, str] = field(default_factory=dict)  # .rs path -> directory of its `mod x;` files
    rust_exports: Mapping[str, Mapping[str, Mapping[str, tuple[tuple[str, str, tuple[str, ...]], ...]]]] = field(
        default_factory=dict)  # crate root -> module path -> name (or *) -> (root, module path, names left)
    java_stems: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # stem -> paths of stem.java
    java_dirs: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # directory -> .java paths
    java_pkg: Mapping[str, str] = field(default_factory=dict)  # .java path -> its package as a path
    java_pkgs: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # package path -> .java paths
    kt_pkg: Mapping[str, str] = field(default_factory=dict)  # .kt path -> its package as a path
    kt_names: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # package -> name -> .kt paths
    cs_types: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # ns -> type -> files
    cs_global: tuple[str, ...] = ()  # namespaces every file uses (global using)
    cs_projects: tuple[str, ...] = ()  # directories holding a .csproj, longest first
    cs_visible: Mapping[str, frozenset[str]] = field(default_factory=dict)  # project dir -> dirs it sees
    cs_assemblies: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # assembly name -> its .csproj files
    php_psr4: tuple[tuple[str, str], ...] = ()  # (namespace prefix with \\, directory), longest first
    php_decls: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # fq class or function -> files
    php_shorts: frozenset[str] = frozenset()  # the last segment of every php_decls key
    swift_module: Mapping[str, str] = field(default_factory=dict)  # .swift path -> its module directory
    swift_targets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # module name -> directories
    swift_names: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # module -> name -> files
    swift_public: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # the public ones
    py_index: Mapping[str, str] = field(default_factory=dict)  # dotted Python module -> path
    rb_load_paths: tuple[str, ...] = ()  # Ruby load path directories (lib/, gemspec require_paths, -I)
    rb_consts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # Ruby constant path -> files
    c_include_dirs: tuple[str, ...] = ()  # C/C++ include directories: build files first, then include/ and src/
    c_stems: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # C/C++ file stem -> its paths
    c_targets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # C/C++ file -> files of its CMake command
    c_support: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # directory -> its C/C++ non-test sources
    c_names: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # file name -> paths an include may name
    cobol_books: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # COBOL upper-case stem -> files
    cobol_programs: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # PROGRAM-ID -> COBOL files
    docker_contexts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # Dockerfile -> Compose build contexts
    proto_files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # x.proto -> its repo paths
    stub_contract: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # generated stub -> its .proto
    stub_names: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # kind -> stub name -> .proto
    pyi_index: Mapping[str, str] = field(default_factory=dict)  # dotted module with only a .pyi -> the .pyi
    pyi_files: tuple[str, ...] = ()  # every .pyi, for a file that runs a type checker
    gql_generated: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # codegen output -> .graphql inputs
    tf_decls: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)  # Terraform dir -> address -> files
    sql_defs: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # SQL table, view or routine -> the SQL files that define it

    @cached_property
    def _derived(self) -> dict[str, object]:
        return {}

    def derived(self, key: str, build: Callable[[], object]) -> object:
        """build() once per RepoFacts: a set or index an external-import rule derives from a field,
        so it is not rebuilt for every file."""
        got = self._derived
        if key not in got:
            got[key] = build()
        return got[key]


def _norm(path: str) -> str | None:
    p = posixpath.normpath(path)
    if p.startswith("../") or p == ".." or p.startswith("/"):
        return None
    return p.removeprefix("./")


def _common_dirs(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a.split("/"), b.split("/")):
        if x != y:
            break
        n += 1
    return n


def _token_overlap(a: str, b: str) -> float:
    """How many of the words (split at / - _ .) two source roots have in common, 0 to 1."""
    x, y = set(re.split(r"[/\-_.]", a)), set(re.split(r"[/\-_.]", b))
    return len(x & y) / len(x | y) if x | y else 0.0


def _enc(v: object, t: object) -> object:
    import collections.abc
    import typing
    o, args = typing.get_origin(t), typing.get_args(t)
    if o in (collections.abc.Mapping, dict):
        return [[_enc(k, args[0]), _enc(x, args[1])] for k, x in v.items()]  # keeps the order
    if o is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            return [_enc(x, args[0]) for x in v]
        return [_enc(x, a) for x, a in zip(v, args)]
    if o is frozenset:
        return sorted((_enc(x, args[0]) for x in v), key=repr)
    return v


def _dec(v: object, t: object) -> object:
    import collections.abc
    import typing
    o, args = typing.get_origin(t), typing.get_args(t)
    if o in (collections.abc.Mapping, dict):
        return {_dec(k, args[0]): _dec(x, args[1]) for k, x in v}
    if o is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_dec(x, args[0]) for x in v)
        return tuple(_dec(x, a) for x, a in zip(v, args))
    if o is frozenset:
        return frozenset(_dec(x, args[0]) for x in v)
    return v


def facts_to_json(f: RepoFacts) -> dict:
    """f as plain JSON, by its field types, so the facts store can keep it (card 1590)."""
    import dataclasses
    import typing
    hints = typing.get_type_hints(RepoFacts)
    return {x.name: _enc(getattr(f, x.name), hints[x.name]) for x in dataclasses.fields(RepoFacts)}


def facts_from_json(obj: dict) -> RepoFacts:
    """The RepoFacts facts_to_json made: equal to it, with the same order in every mapping."""
    import typing
    hints = typing.get_type_hints(RepoFacts)
    return RepoFacts(**{k: _dec(v, hints[k]) for k, v in obj.items()})
