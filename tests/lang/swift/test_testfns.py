"""Swift test functions (rco.lang.swift.testfns)."""
from rco.lang.engine import scan
from rco.lang.swift.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "swift"))]


def test_xctest_swift_testing_and_hooks():
    text = (
        "final class T: XCTestCase {\n"
        "    override func setUp() { }\n"
        "    func testGet() { f() }\n"
        "    @Test func put() { }\n"
        "    /// doc\n    @available(iOS 1, *)\n    @Test(\"x\")\n    func more() { }\n"
        "    func helper() -> Int { 3 }\n"
        "}\n")
    assert _spans(text) == [("setUp", "hook"), ("testGet", "test"), ("put", "test"), ("more", "test"),
                            ("helper", "fn")]


def test_a_protocol_requirement_has_no_span_and_a_where_clause_is_read():
    text = "protocol P {\n    func req()\n    func other() -> Int\n}\nfunc g<T>(_ x: T) -> T\n    where T: P { x }\n"
    assert _spans(text) == [("g", "fn")]
