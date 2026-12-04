"""JS/TS, Java and Rust test-function selection (used by select_nodes)."""
from rco.ci.nodes import select_nodes

# --- JS / TS -----------------------------------------------------------------

JS_LIB = b"""export class Store {
  get(key: string): string { return key; }
}
export function open(): Store { return new Store(); }
export function put(key: string): void {}
"""

JS_LIB2 = b"""export class Store {
  get(key: string): string { return key; }
}
export function open(): Store { const s = new Store(); return s; }
export function put(key: string): void {}
"""

JS_TEST = b"""import { open, put } from "./store";
test("get", () => { open().get("k"); });
it("put", () => { put("k"); });
"""


def _sel(changed, tests, files, base, head):
    return select_nodes(list(changed), list(tests), list(files), base, head, {})


def test_a_changed_js_func_selects_only_the_tests_that_name_it():
    files = ["store.ts", "store.test.ts"]
    base = {"store.ts": JS_LIB, "store.test.ts": JS_TEST}
    head = {"store.ts": JS_LIB2, "store.test.ts": JS_TEST}
    n = _sel(["store.ts"], ["store.test.ts"], files, base, head)
    assert n.nodes == ("store.test.ts::get",)
    assert "store.test.ts::put" not in n.nodes


def test_a_changed_js_test_is_selected():
    test2 = JS_TEST + b"\ntest(\"extra\", () => { open(); });\n"
    files = ["store.test.ts"]
    n = _sel(["store.test.ts"], ["store.test.ts"], files,
             {"store.test.ts": JS_TEST}, {"store.test.ts": test2})
    assert n.nodes == ("store.test.ts::extra",)


# --- Java --------------------------------------------------------------------

JV_LIB = b"""package app;
public class Store {
    public String get(String key) { return key; }
    public void put(String key) {}
}
"""

JV_LIB2 = b"""package app;
public class Store {
    public String get(String key) { return key + ""; }
    public void put(String key) {}
}
"""

JV_TEST = b"""package app;
public class StoreTest {
    public void testGet() { new Store().get("k"); }
    public void testPut() { new Store().put("k"); }
}
"""


def test_a_changed_java_method_selects_only_the_tests_that_name_it():
    files = ["app/Store.java", "app/StoreTest.java"]
    base = {"app/Store.java": JV_LIB, "app/StoreTest.java": JV_TEST}
    head = {"app/Store.java": JV_LIB2, "app/StoreTest.java": JV_TEST}
    n = _sel(["app/Store.java"], ["app/StoreTest.java"], files, base, head)
    assert n.nodes == ("app/StoreTest.java::testGet",)
    assert "app/StoreTest.java::testPut" not in n.nodes


def test_a_changed_java_test_method_is_selected():
    test2 = JV_TEST.replace(b"public void testPut() { new Store().put(\"k\"); }",
                            b"public void testPut() { new Store().put(\"k\"); }\n    public void testExtra() { new Store().get(\"x\"); }")
    n = _sel(["app/StoreTest.java"], ["app/StoreTest.java"], ["app/StoreTest.java"],
             {"app/StoreTest.java": JV_TEST}, {"app/StoreTest.java": test2})
    assert n.nodes == ("app/StoreTest.java::testExtra",)


# --- Rust --------------------------------------------------------------------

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


def test_python_selection_is_unchanged():
    lib = b"def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n"
    lib2 = b"def add(a, b):\n    return a + b + 0\n\ndef mul(a, b):\n    return a * b\n"
    test = b"from lib import add, mul\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_mul():\n    assert mul(2, 3) == 6\n"
    n = _sel(["lib.py"], ["test_lib.py"], ["lib.py", "test_lib.py"],
             {"lib.py": lib, "test_lib.py": test},
             {"lib.py": lib2, "test_lib.py": test})
    assert n.nodes == ("test_lib.py::test_add",)


def test_a_changed_rust_fn_selects_a_unit_test_in_the_same_file():
    lib = RS_LIB + b"\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn gets() { open(); }\n}\n"
    lib2 = RS_LIB2 + b"\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn gets() { open(); }\n}\n"
    n = _sel(["src/store.rs"], [], ["src/store.rs"],
             {"src/store.rs": lib}, {"src/store.rs": lib2})
    assert n.nodes == ("src/store.rs::gets",)
