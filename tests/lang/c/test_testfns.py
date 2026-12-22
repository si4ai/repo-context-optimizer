"""C and C++ test functions (rco.lang.c.testfns)."""
from rco.lang.engine import scan
from rco.lang.c.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "c"))]


def test_macros_and_named_functions():
    text = (
        "void test_add(void) { add(1, 2); }\n"
        "static int helper(int x) { return x; }\n"
        "TEST(Suite, Name) { helper(1); }\n"
        "TEST_F(Fixture, Other) { }\n"
        "TEST_CASE(\"does it\", \"[x]\") { add(1, 2); }\n"
        "BOOST_AUTO_TEST_CASE(boosted) { }\n"
        "void setUp(void) { }\n"
        "int main(int argc, char **argv) {\n  if (argc) { return 1; }\n  while (1) { }\n  return 0;\n}\n")
    assert _spans(text) == [("test_add", "test"), ("helper", "fn"), ("Suite.Name", "test"),
                            ("Fixture.Other", "test"), ("does it", "test"), ("boosted", "test"),
                            ("setUp", "hook"), ("main", "fn")]


def test_a_cpp_method_defined_in_a_class_or_with_a_qualified_name():
    text = (
        "class T : public ::testing::Test {\n  void SetUp() override { }\n  int get() const { return 1; }\n};\n"
        "int Store::put(int k) { return k; }\n")
    assert _spans(text) == [("SetUp", "hook"), ("get", "fn"), ("put", "fn")]


def test_a_prototype_has_no_span():
    assert _spans("int add(int a, int b);\nvoid f(void) = delete;\n") == []
