"""Java function spans for test selection (rco.lang.java.testfns)."""
from rco.lang.engine import scan
from rco.lang.java.testfns import spans


def test_package_private_and_annotated_methods_are_spans():
    src = "class T {\n    String hidden() { return \"\"; }\n    @Test\n    void checks() { }\n    @BeforeEach\n    void init() { }\n}\n"
    got = {sp.name: sp.kind for sp in spans(scan(src, "java"))}
    assert got == {"hidden": "fn", "checks": "test", "init": "hook"}
