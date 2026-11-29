"""Rust import edges (rco.lang.rust.edges)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_rust_edges():
    files = {"Cargo.toml": '[package]\nname = "app"\n',
             "src/lib.rs": "pub mod net;\nmod util;\nuse crate::net::http::Client;\nuse shared::Thing;\n",
             "src/net/mod.rs": "pub mod http;\nuse super::util::helper;\n",
             "src/net/http.rs": "", "src/util.rs": "",
             "shared/Cargo.toml": '[package]\nname = "shared"\n', "shared/src/lib.rs": ""}
    assert _edges(files, "src/lib.rs") == ("shared/src/lib.rs", "src/net/http.rs",
                                           "src/net/mod.rs", "src/util.rs")
    assert _edges(files, "src/net/mod.rs") == ("src/net/http.rs", "src/util.rs")
