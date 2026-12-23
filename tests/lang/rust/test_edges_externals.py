"""External imports of one Rust file (rco.lang.rust.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_rust_externals_are_the_crates_no_repo_crate_or_local_module_answers_to():
    files = {"Cargo.toml": '[package]\nname = "app"\n\n[dependencies]\nserde = "1"\n',
             "src/lib.rs": "pub fn f() {}\n", "src/util.rs": "pub fn y() {}\n",
             "src/main.rs": ("use std::io;\nuse serde::{Deserialize, Serialize};\nuse crate::util::y;\nmod util;\n"
                             "use util::y as z;\nuse app::f;\nuse Direction::*;\nextern crate tokio;\n")}
    assert _ext(files, "src/main.rs") == ("serde", "std", "tokio")
