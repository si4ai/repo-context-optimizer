"""Import edges of one Rust file, and the repo facts they need (rules in rco.lang.rust).

index builds each crate's module tree the way rustc does: from every crate root
Cargo knows (lib, bins, tests, examples, benches, build script, and the paths
Cargo.toml names), through `mod` declarations (`foo.rs` or `foo/mod.rs`, inline
`mod x { }` blocks, `#[path]`). A `use` path (`crate::`, `self::`, `super::`, a
child module, a workspace crate; brace groups too) walks that tree, then follows
`pub use` re-exports to the file that holds the name. A file no crate root
reaches keeps the directory rule (_fallback).
"""

from __future__ import annotations

from rco.lang.rust.edges.syntax import (
    _RS_MOD,
    _RS_PATH_ATTR,
    _RS_USE,
    _RS_EXTERN,
    _RS_INCLUDE,
    _RS_PUB,
    _RS_TOKEN,
    _MAX_HOPS,
    _join,
    _rs_file,
    _inline,
    _stack,
    _decls,
)
from rco.lang.rust.edges.use_tree import _use_trees, _parse
from rco.lang.rust.edges.cargo import _parse_cargo_bytes, _CargoReader, _roots
from rco.lang.rust.edges.mod_summary import _scan_rs_summary, _RustSummaryReader, _decls_from_summary
from rco.lang.rust.edges.resolve import (
    _fetch_rs,
    _walk,
    _start,
    _descend,
    _fallback,
    _includes,
)
from rco.lang.rust.edges.index import (
    _rs,
    _CRATE_NAME,
    _rs_externals,
    _rs_uses,
    _exports_from_summary,
    index,
)

__all__ = [
    "_RS_MOD",
    "_RS_PATH_ATTR",
    "_RS_USE",
    "_RS_EXTERN",
    "_RS_INCLUDE",
    "_RS_PUB",
    "_RS_TOKEN",
    "_MAX_HOPS",
    "_join",
    "_rs_file",
    "_inline",
    "_stack",
    "_decls",
    "_use_trees",
    "_parse",
    "_parse_cargo_bytes",
    "_scan_rs_summary",
    "_CargoReader",
    "_RustSummaryReader",
    "_decls_from_summary",
    "_roots",
    "_fetch_rs",
    "_walk",
    "_start",
    "_descend",
    "_fallback",
    "_includes",
    "_rs",
    "_CRATE_NAME",
    "_rs_externals",
    "_rs_uses",
    "_exports_from_summary",
    "index",
]
