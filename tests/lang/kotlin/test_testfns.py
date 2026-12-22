"""Kotlin test functions (rco.lang.kotlin.testfns)."""
from rco.lang.engine import scan
from rco.lang.kotlin.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "kotlin"))]


def test_annotated_named_and_hook_functions():
    text = (
        "class T {\n"
        "    @Test fun one() { f() }\n"
        "    @ParameterizedTest\n    @ValueSource(ints = [1])\n    fun two(n: Int) { f(n) }\n"
        "    fun testThree() { f() }\n"
        "    @BeforeEach fun init() {}\n"
        "    fun setUp() {}\n"
        "    private fun helper() = Store()\n"
        "}\n")
    assert _spans(text) == [("one", "test"), ("two", "test"), ("testThree", "test"), ("init", "hook"),
                            ("setUp", "hook"), ("helper", "fn")]


def test_a_backtick_name_is_the_name_without_the_ticks():
    text = "class T {\n    @Test\n    fun `gets a key`() { f() }\n}\n"
    assert _spans(text) == [("gets a key", "test")]


def test_an_expression_body_runs_to_the_end_of_its_chain():
    text = "fun a() = list\n    .map { it }\n    .first()\nfun b() = 1\n"
    s = scan(text, "kotlin")
    got = TEST_FNS.spans(s)
    assert [x.name for x in got] == ["a", "b"]
    assert s.text[got[0].start:got[0].end].endswith(".first()")


def test_an_abstract_or_interface_function_has_no_span():
    assert _spans("interface I {\n    fun a(): Int\n    fun b(): Int\n}\n") == []


def test_an_annotated_one_liner_does_not_annotate_the_next_function():
    text = "class T {\n    @Test fun a() = f()\n    fun b() = g()\n}\n"
    assert _spans(text) == [("a", "test"), ("b", "fn")]
