"""Rust test-function selection (used by select_nodes)."""
from rco.ci.nodes import select_nodes


def _sel(changed, tests, files, base, head):
    return select_nodes(list(changed), list(tests), list(files), base, head, {})


RS_LIB = b"""pub struct Store { pub name: String }
impl Store {
    pub fn get(&self, key: &str) -> String { key.to_string() }
    pub fn put(&self, key: &str) {}
}
pub fn open() -> Store { Store { name: String::new() } }
"""

RS_LIB2 = b"""pub struct Store { pub name: String }
impl Store {
    pub fn get(&self, key: &str) -> String { key.to_string() }
    pub fn put(&self, key: &str) {}
}
pub fn open() -> Store { Store { name: String::from("") } }
"""

RS_TEST = b"""#[test]
fn get() { shop::open(); }

#[test]
fn put() { Store { name: String::new() }.put("k"); }
"""


def test_a_changed_rust_fn_selects_only_the_tests_that_name_it():
    files = ["src/store.rs", "tests/store.rs"]
    base = {"src/store.rs": RS_LIB, "tests/store.rs": RS_TEST}
    head = {"src/store.rs": RS_LIB2, "tests/store.rs": RS_TEST}
    n = _sel(["src/store.rs"], ["tests/store.rs"], files, base, head)
    assert n.nodes == ("tests/store.rs::get",)
    assert "tests/store.rs::put" not in n.nodes


def test_a_changed_rust_test_fn_is_selected():
    test2 = RS_TEST + b"\n#[test]\nfn extra() { shop::open(); }\n"
    n = _sel(["tests/store.rs"], ["tests/store.rs"], ["tests/store.rs"],
             {"tests/store.rs": RS_TEST}, {"tests/store.rs": test2})
    assert n.nodes == ("tests/store.rs::extra",)


def test_a_changed_rust_fn_selects_a_unit_test_in_the_same_file():
    lib = RS_LIB + b"\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn gets() { open(); }\n}\n"
    lib2 = RS_LIB2 + b"\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn gets() { open(); }\n}\n"
    n = _sel(["src/store.rs"], [], ["src/store.rs"],
             {"src/store.rs": lib}, {"src/store.rs": lib2})
    assert n.nodes == ("src/store.rs::gets",)
