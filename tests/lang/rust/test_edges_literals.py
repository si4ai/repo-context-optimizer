"""Rust edges from a literal include! (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".rs")}


LIB = {"src/lib.rs": "mod x;\n", "src/gen/table.rs": "pub const T: u8 = 1;\n", "src/x.rs": "pub fn f() {}\n"}


def test_include_with_a_literal_rs_path_is_an_edge_relative_to_the_file():
    files = {**LIB, "src/x.rs": 'include!("gen/table.rs");\n', "src/gen/more.rs": 'include!("../x.rs");\n'}
    got = _edges(files)
    assert got["src/x.rs"] == ("src/gen/table.rs",)
    assert got["src/gen/more.rs"] == ("src/x.rs",)


def test_only_a_spelled_out_in_repo_rs_file_is_read():
    rs = ('include!(concat!(env!("OUT_DIR"), "/table.rs"));\ninclude!("gen/missing.rs");\ninclude!("/gen/table.rs");\n'
          'include_str!("gen/table.rs");\ninclude!(r"gen/table.rs");\ninclude!(name);\n// include!("gen/table.rs")\n'
          'let s = "include!(\\"gen/table.rs\\")";\n')
    assert _edges({**LIB, "src/x.rs": rs})["src/x.rs"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "src/x.rs": 'include!("gen/table.rs");\n'}
    assert _edges(files) == _edges(files)
