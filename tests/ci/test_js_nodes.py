"""JS/TS test-function selection (used by select_nodes)."""
from rco.ci.nodes import select_nodes


def _sel(changed, tests, files, base, head):
    return select_nodes(list(changed), list(tests), list(files), base, head, {})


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


def test_python_selection_is_unchanged():
    lib = b"def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n"
    lib2 = b"def add(a, b):\n    return a + b + 0\n\ndef mul(a, b):\n    return a * b\n"
    test = b"from lib import add, mul\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_mul():\n    assert mul(2, 3) == 6\n"
    n = _sel(["lib.py"], ["test_lib.py"], ["lib.py", "test_lib.py"],
             {"lib.py": lib, "test_lib.py": test},
             {"lib.py": lib2, "test_lib.py": test})
    assert n.nodes == ("test_lib.py::test_add",)
