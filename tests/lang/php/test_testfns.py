"""PHP test functions (rco.lang.php.testfns)."""
from rco.lang.engine import scan
from rco.lang.php.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "php"))]


def test_named_docblock_and_attribute_tests():
    text = (
        "<?php\nclass T extends TestCase {\n"
        "    /**\n     * @dataProvider cases\n     * @test\n     */\n"
        "    public function it_gets(): void { f(); }\n"
        "    #[Test]\n    #[DataProvider('cases')]\n    public function plain(): void { }\n"
        "    public function testPut(): void { }\n"
        "    protected function setUp(): void { }\n"
        "    /** @before */\n    public function prepare(): void { }\n"
        "    public static function cases(): array { return []; }\n"
        "}\n")
    assert _spans(text) == [("it_gets", "test"), ("plain", "test"), ("testPut", "test"), ("setUp", "hook"),
                            ("prepare", "hook"), ("cases", "fn")]


def test_an_interface_method_and_a_closure_have_no_span():
    text = "<?php\ninterface I { public function a(): int; }\n$f = function () { return 1; };\n"
    assert _spans(text) == []
