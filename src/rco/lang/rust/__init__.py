"""Rust: the code contract, import edges and test rules.

Edges: `mod x;` maps to x.rs or x/mod.rs beside the file; `use crate::`,
`use super::` and `use self::` paths map to the longest matching file under
the crate root; `use other_crate::` maps to an in-repo crate's lib.rs, by its
Cargo.toml package name.
"""
from __future__ import annotations

from rco.lang.rust.edges import _rs, index
from rco.lang.rust.extract import RUST_EXT, RustExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:  # cargo integration tests: <crate>/tests/*.rs
    return len(parts) >= 2 and parts[-2] in ("tests", "test")


LANGUAGE = Language(
    name="rust", exts=RUST_EXT, extractor=RustExtractor(), index=index, edges=_rs,
    manifests=("Cargo.toml",), root_manifests=("Cargo.toml",), is_test=is_test, build_files=("Cargo.toml", "Cargo.lock"),
    decls=(r"\bfn\s+{n}\b",), fn_words={"rust": "fn "}, member_sep=r"(?:\.|::)",
)
