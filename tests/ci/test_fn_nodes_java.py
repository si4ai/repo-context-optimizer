"""Java test-function selection through the shared fn_nodes rule (used by select_nodes)."""
from rco.ci.nodes import select_nodes


def _sel(changed, tests, files, base, head):
    return select_nodes(list(changed), list(tests), list(files), base, head, {})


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
