"""C# test functions (rco.lang.csharp.testfns)."""
from rco.lang.engine import scan
from rco.lang.csharp.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "csharp"))]


def test_attribute_marked_tests_hooks_and_helpers():
    text = (
        "public class T\n{\n"
        "    [Fact]\n    public void A() { F(); }\n"
        "    [Theory, InlineData(1)]\n    public async Task B(int n)\n    {\n        await F(n);\n    }\n"
        "    [Test] public void C() { }\n"
        "    [TestMethod]\n    public void D() { }\n"
        "    [SetUp]\n    public void Init() { }\n"
        "    public void Dispose() { }\n"
        "    private int H() => 3;\n"
        "}\n")
    assert _spans(text) == [("A", "test"), ("B", "test"), ("C", "test"), ("D", "test"), ("Init", "hook"),
                            ("Dispose", "hook"), ("H", "fn")]


def test_statements_constructors_and_abstract_methods_are_not_functions():
    text = (
        "public class T\n{\n"
        "    public T() { }\n"
        "    public abstract void Go();\n"
        "    public void M(int x)\n    {\n        if (x > 0) { F(); }\n        foreach (var a in x) { }\n"
        "        var s = new S() { X = 1 };\n        return;\n    }\n"
        "}\n")
    assert _spans(text) == [("M", "fn")]


def test_an_expression_body_ends_at_its_semicolon():
    s = scan("class T {\n  int H() => a(\n  1);\n  void K() { }\n}\n", "csharp")
    got = TEST_FNS.spans(s)
    assert [x.name for x in got] == ["H", "K"]
    assert s.text[got[0].start:got[0].end].endswith("1);")
