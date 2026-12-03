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


CARGO = '[package]\nname = "app"\n'


def test_mod_file_forms_and_path_attribute():
    files = {"Cargo.toml": CARGO,
             "src/lib.rs": 'mod a;\nmod b;\n#[path = "gen/out.rs"]\nmod generated;\n',
             "src/a.rs": "pub(crate) mod c;\n", "src/a/c.rs": "",
             "src/b/mod.rs": "mod d;\n", "src/b/d.rs": "",
             "src/gen/out.rs": "mod inner;\n", "src/gen/inner.rs": ""}
    assert _edges(files, "src/lib.rs") == ("src/a.rs", "src/b/mod.rs", "src/gen/out.rs")
    assert _edges(files, "src/a.rs") == ("src/a/c.rs",)
    assert _edges(files, "src/b/mod.rs") == ("src/b/d.rs",)
    # a file loaded through #[path] keeps its children beside it, as mod.rs does
    assert _edges(files, "src/gen/out.rs") == ("src/gen/inner.rs",)


def test_brace_groups_and_leading_brace_use():
    files = {"Cargo.toml": CARGO,
             "src/lib.rs": "pub mod net;\npub mod util;\nmod run;\n",
             "src/net/mod.rs": "pub mod http;\npub mod tcp;\n",
             "src/net/http.rs": "", "src/net/tcp.rs": "", "src/util.rs": "",
             "src/run.rs": "use std::{io, fs};\nuse {\n    crate::util,\n    crate::net::{http::Client, tcp::{self, Conn}},\n};\n"}
    assert _edges(files, "src/run.rs") == ("src/net/http.rs", "src/net/tcp.rs", "src/util.rs")


def test_super_self_and_inline_modules():
    files = {"Cargo.toml": CARGO,
             "src/lib.rs": "mod a;\nmod top;\n",
             "src/top.rs": "", "src/a.rs": "mod c;\nmod d;\nuse self::c::X;\nuse super::top::T;\n"
             "mod tests {\n    use super::d::Y;\n    use super::super::top::Z;\n}\n",
             "src/a/c.rs": "use super::super::top::T;\nuse super::d::Y;\n", "src/a/d.rs": ""}
    assert _edges(files, "src/a.rs") == ("src/a/c.rs", "src/a/d.rs", "src/top.rs")
    assert _edges(files, "src/a/c.rs") == ("src/a/d.rs", "src/top.rs")


def test_pub_use_re_export_reaches_the_defining_file():
    files = {"Cargo.toml": CARGO,
             "src/lib.rs": "pub mod flags;\nmod main_args;\n",
             "src/flags/mod.rs": "mod hiargs;\nmod low;\nmod glob;\npub use self::hiargs::HiArgs;\n"
             "pub(crate) use low::{LowArgs as Low, Mode};\npub use glob::*;\npub struct Own;\n",
             "src/flags/hiargs.rs": "pub struct HiArgs;\n", "src/flags/low.rs": "pub struct LowArgs;\n",
             "src/flags/glob.rs": "pub fn star() {}\n",
             "src/main_args.rs": "use crate::flags::{HiArgs, Low, Own, star};\n"}
    assert _edges(files, "src/main_args.rs") == ("src/flags/glob.rs", "src/flags/hiargs.rs",
                                                 "src/flags/low.rs", "src/flags/mod.rs")


def test_cargo_target_paths_and_integration_test_crates():
    files = {"Cargo.toml": '[package]\nname = "rg"\n[[bin]]\nname = "rg"\npath = "crates/core/main.rs"\n'
             '[[test]]\nname = "integration"\npath = "tests/tests.rs"\n',
             "crates/core/main.rs": "mod flags;\nuse flags::HiArgs;\n",
             "crates/core/flags/mod.rs": "mod hiargs;\npub use hiargs::HiArgs;\n",
             "crates/core/flags/hiargs.rs": "use crate::flags::HiArgs as _;\n",
             "tests/tests.rs": "mod util;\nmod binary;\n", "tests/util.rs": "",
             "tests/binary.rs": "use crate::util::{Dir, cmd};\n"}
    assert _edges(files, "crates/core/main.rs") == ("crates/core/flags/hiargs.rs", "crates/core/flags/mod.rs")
    assert _edges(files, "crates/core/flags/hiargs.rs") == ("crates/core/flags/mod.rs",)
    assert _edges(files, "tests/tests.rs") == ("tests/binary.rs", "tests/util.rs")
    assert _edges(files, "tests/binary.rs") == ("tests/util.rs",)


def test_workspace_crate_paths_follow_its_re_exports():
    files = {"Cargo.toml": CARGO, "src/lib.rs": "use grep_core::Matcher;\nuse {grep_core::sink::Sink};\n",
             "core/Cargo.toml": '[package]\nname = "grep-core"\n',
             "core/src/lib.rs": "mod matcher;\npub mod sink;\npub use crate::matcher::Matcher;\n",
             "core/src/matcher.rs": "", "core/src/sink.rs": ""}
    assert _edges(files, "src/lib.rs") == ("core/src/lib.rs", "core/src/matcher.rs", "core/src/sink.rs")


def test_a_file_no_crate_root_reaches_keeps_the_directory_rule():
    files = {"Cargo.toml": CARGO, "src/lib.rs": "",
             "src/orphan.rs": "mod kid;\nuse crate::util::X;\n", "src/orphan/kid.rs": "", "src/util.rs": ""}
    assert _edges(files, "src/orphan.rs") == ("src/orphan/kid.rs", "src/util.rs")


def test_pub_extern_crate_re_exports_a_workspace_crate():
    files = {"Cargo.toml": '[package]\nname = "grep"\n',
             "src/lib.rs": "pub extern crate grep_regex as regex;\n",
             "examples/simple.rs": "use grep::regex::RegexMatcher;\n",
             "regex/Cargo.toml": '[package]\nname = "grep-regex"\n',
             "regex/src/lib.rs": "mod matcher;\npub use crate::matcher::RegexMatcher;\n", "regex/src/matcher.rs": ""}
    assert _edges(files, "src/lib.rs") == ("regex/src/lib.rs",)
    assert _edges(files, "examples/simple.rs") == ("regex/src/lib.rs", "regex/src/matcher.rs", "src/lib.rs")
