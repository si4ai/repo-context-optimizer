"""Repo facts the import edge rules read beyond one file, and the path helpers they share."""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True)
class RepoFacts:
    """What edge rules need beyond one file: every path, plus manifest facts."""

    paths: frozenset[str]
    js_packages: Mapping[str, str] = field(default_factory=dict)  # package.json name -> its directory
    js_mains: Mapping[str, str] = field(default_factory=dict)  # package.json name -> its main or module entry, repo path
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
