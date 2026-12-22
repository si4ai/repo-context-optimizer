"""Test-function selection for Kotlin, C#, Swift, PHP, Ruby and C and C++ (rco.ci.fn_nodes)."""
import pytest

from rco.ci.fn_nodes import is_fn_file, is_fn_test, pick_fn_tests
from rco.ci.nodes import select_nodes

HOOK_WHY = "a fixture hook or code outside its test functions changed"
OUTSIDE_WHY = "a change outside any function reaches it"
UNNAMED_WHY = "no test function names a change"

# per language: the source file, its test file, the test names, the pieces the markers take
# in the base and in the head. @B@ is the body of get (named by the get test), @U@ the body of
# unused (named by no test), @F@ a line outside any function, @H@ the body of a fixture hook,
# @T@ a line in the get test.
LANGS = {
    "kotlin": dict(
        lib="app/Store.kt", test="app/StoreTest.kt", get="getsKey", put="putsKey",
        lib_text="package app\nclass Store {\n@F@\n    fun get(key: String): String { return @B@ }\n"
                 "    fun put(key: String) {}\n    fun unused() { @U@ }\n}\n",
        test_text="package app\nclass StoreTest {\n    @BeforeEach fun init() { @H@ }\n"
                  "    @Test fun getsKey() { Store().get(\"k\"); @T@ }\n"
                  "    @Test fun putsKey() { Store().put(\"k\") }\n}\n",
        base=dict(B="key", U="", F="", H="", T=""),
        head=dict(B="key + \"\"", U="val u = 1", F="    val limit = 3", H="reset()", T="log()")),
    "csharp": dict(
        lib="App/Store.cs", test="App/StoreTests.cs", get="GetsKey", put="PutsKey",
        lib_text="namespace App;\npublic class Store\n{\n@F@\n    public string Get(string key) { return @B@; }\n"
                 "    public void Put(string key) { }\n    public void Unused() { @U@ }\n}\n",
        test_text="namespace App;\npublic class StoreTests\n{\n    [SetUp]\n    public void Init() { @H@ }\n"
                  "    [Fact]\n    public void GetsKey() { new Store().Get(\"k\"); @T@ }\n"
                  "    [Fact]\n    public void PutsKey() { new Store().Put(\"k\"); }\n}\n",
        base=dict(B="key", U="", F="", H="", T=""),
        head=dict(B="key + \"\"", U="var u = 1;", F="    public const int Limit = 3;", H="Reset();", T="Log();")),
    "swift": dict(
        lib="Sources/App/Store.swift", test="Tests/AppTests/StoreTests.swift", get="testGet", put="testPut",
        lib_text="public struct Store {\n@F@\n    public func get(_ key: String) -> String { return @B@ }\n"
                 "    public func put(_ key: String) {}\n    public func unused() { @U@ }\n}\n",
        test_text="final class StoreTests: XCTestCase {\n    override func setUp() { @H@ }\n"
                  "    func testGet() { _ = Store().get(\"k\"); @T@ }\n"
                  "    func testPut() { Store().put(\"k\") }\n}\n",
        base=dict(B="key", U="", F="", H="", T=""),
        head=dict(B="key + \"\"", U="let u = 1", F="    public static let limit = 3", H="reset()", T="log()")),
    "php": dict(
        lib="src/Store.php", test="tests/StoreTest.php", get="testGet", put="testPut",
        lib_text="<?php\nclass Store {\n@F@\n    public function get(string $key): string { return @B@; }\n"
                 "    public function put(string $key): void {}\n    public function unused(): void { @U@ }\n}\n",
        test_text="<?php\nclass StoreTest extends TestCase {\n    public function setUp(): void { @H@ }\n"
                  "    public function testGet(): void { (new Store())->get('k'); @T@ }\n"
                  "    public function testPut(): void { (new Store())->put('k'); }\n}\n",
        base=dict(B="$key", U="", F="", H="", T=""),
        head=dict(B="$key . ''", U="$u = 1;", F="    const LIMIT = 3;", H="$this->reset();", T="log();")),
    "ruby": dict(
        lib="lib/store.rb", test="spec/store_spec.rb", get="gets a key", put="puts a key",
        lib_text="class Store\n@F@\n  def get(key)\n    @B@\n  end\n  def put(key)\n  end\n"
                 "  def unused\n    @U@\n  end\nend\n",
        test_text="describe Store do\n  before do\n    @H@\n  end\n  it \"gets a key\" do\n"
                  "    Store.new.get(\"k\")\n    @T@\n  end\n  it \"puts a key\" do\n"
                  "    Store.new.put(\"k\")\n  end\nend\n",
        base=dict(B="key", U="", F="", H="", T=""),
        head=dict(B="key.to_s", U="u = 1", F="  LIMIT = 3", H="reset", T="log")),
    "c": dict(
        lib="src/lib.c", test="tests/test_lib.c", get="test_get", put="test_put",
        lib_text="@F@\nint get(int key) { return @B@; }\nint put(int key) { return 0; }\nvoid unused(void) { @U@ }\n",
        test_text="void setUp(void) { @H@ }\nvoid test_get(void) { get(1); @T@ }\nvoid test_put(void) { put(1); }\n",
        base=dict(B="key", U="", F="", H="", T=""),
        head=dict(B="key + 0", U="int u = 1;", F="int limit = 3;", H="reset();", T="log();")),
}


def _fill(text: str, parts: dict[str, str], **over: str) -> bytes:
    for k, v in {**parts, **over}.items():
        text = text.replace(f"@{k}@", v)
    return text.encode()


def _sel(lang: str, change: str, in_test: bool = False):
    c = LANGS[lang]
    head_over = {change: c["head"][change]}
    files = [c["lib"], c["test"]]
    base = {c["lib"]: _fill(c["lib_text"], c["base"]), c["test"]: _fill(c["test_text"], c["base"])}
    head = dict(base)
    path = c["test"] if in_test else c["lib"]
    text = c["test_text"] if in_test else c["lib_text"]
    head[path] = _fill(text, c["base"], **head_over)
    return select_nodes([path], [c["test"]], files, base, head, {}), c


@pytest.mark.parametrize("lang", LANGS)
def test_a_changed_function_selects_only_the_test_that_names_it(lang):
    n, c = _sel(lang, "B")
    assert n.nodes == (f"{c['test']}::{c['get']}",)
    assert n.whole == ()
    assert dict(n.why)[f"{c['test']}::{c['get']}"] == "uses get" or "uses" in dict(n.why)[f"{c['test']}::{c['get']}"]


@pytest.mark.parametrize("lang", LANGS)
def test_a_changed_test_function_is_selected_alone(lang):
    n, c = _sel(lang, "T", in_test=True)
    assert n.nodes == (f"{c['test']}::{c['get']}",)
    assert n.whole == ()


@pytest.mark.parametrize("lang", LANGS)
def test_a_changed_fixture_hook_runs_the_file_whole(lang):
    n, c = _sel(lang, "H", in_test=True)
    assert n.nodes == (c["test"],)
    assert n.whole == ((c["test"], HOOK_WHY),)


@pytest.mark.parametrize("lang", LANGS)
def test_a_change_outside_any_function_runs_the_reached_tests_whole(lang):
    n, c = _sel(lang, "F")
    assert n.nodes == (c["test"],)
    assert n.whole == ((c["test"], OUTSIDE_WHY),)


@pytest.mark.parametrize("lang", LANGS)
def test_a_function_no_test_names_runs_the_file_whole_with_the_reason(lang):
    n, c = _sel(lang, "U")
    assert n.nodes == (c["test"],)
    assert n.whole == ((c["test"], UNNAMED_WHY),)


@pytest.mark.parametrize("lang", LANGS)
def test_the_registry_knows_the_files(lang):
    c = LANGS[lang]
    assert is_fn_file(c["lib"]) and is_fn_file(c["test"])
    assert is_fn_test(c["test"]) and not is_fn_test(c["lib"])


def test_a_function_that_is_gone_or_added_is_a_changed_name():
    c = LANGS["kotlin"]
    base = {c["lib"]: _fill(c["lib_text"], c["base"]), c["test"]: _fill(c["test_text"], c["base"])}
    extra = _fill(c["test_text"], c["base"]).replace(
        b"    @Test fun putsKey()", b"    @Test fun addedKey() { Store().get(\"z\") }\n    @Test fun putsKey()")
    head = {**base, c["test"]: extra}
    n = select_nodes([c["test"]], [c["test"]], [c["test"]], base, head, {})
    assert n.nodes == (f"{c['test']}::addedKey",)


def test_a_helper_in_another_file_carries_the_change_to_the_tests_that_call_it():
    lib = b"package app\nclass Store {\n    fun get(key: String): String { return key }\n}\n"
    lib2 = b"package app\nclass Store {\n    fun get(key: String): String { return key + \"\" }\n}\n"
    helper = b"package app\nfun fixture(): String { return Store().get(\"k\") }\n"
    test = (b"package app\nclass StoreTest {\n    @Test fun viaHelper() { fixture() }\n"
            b"    @Test fun unrelated() { Other().run() }\n}\n")
    base = {"app/Store.kt": lib, "app/Fixture.kt": helper, "app/StoreTest.kt": test}
    head = {**base, "app/Store.kt": lib2}
    files = ["app/Store.kt", "app/Fixture.kt", "app/StoreTest.kt"]
    n = select_nodes(["app/Store.kt"], ["app/StoreTest.kt"], files, base, head, {})
    assert n.nodes == ("app/StoreTest.kt::viaHelper",)


def test_a_test_file_with_no_test_function_runs_whole():
    text = b"package app\nclass NotATest { fun helper() {} }\n"
    got, why = pick_fn_tests("app/NotATest.kt", text, {"helper"})
    assert got == ["app/NotATest.kt"] and why == "no test function found"


def test_a_comment_or_a_string_does_not_name_a_function():
    lib = b"package app\nclass Store {\n    fun get(key: String): String { return key }\n}\n"
    lib2 = lib.replace(b"{ return key }", b"{ return key + \"\" }")
    test = (b"package app\nclass StoreTest {\n    @Test fun a() { /* get */ log(\"get\") }\n"
            b"    @Test fun b() { Store().get(\"k\") }\n}\n")
    base = {"app/Store.kt": lib, "app/StoreTest.kt": test}
    head = {**base, "app/Store.kt": lib2}
    n = select_nodes(["app/Store.kt"], ["app/StoreTest.kt"], ["app/Store.kt", "app/StoreTest.kt"], base, head, {})
    assert n.nodes == ("app/StoreTest.kt::b",)


def test_a_new_import_line_is_not_a_change_outside_the_functions():
    c = LANGS["kotlin"]
    base_lib = _fill(c["lib_text"], c["base"])
    head_lib = _fill(c["lib_text"], c["base"], B="key + \"\"").replace(b"package app\n", b"package app\nimport a.b.C\n")
    base = {c["lib"]: base_lib, c["test"]: _fill(c["test_text"], c["base"])}
    head = {**base, c["lib"]: head_lib}
    n = select_nodes([c["lib"]], [c["test"]], [c["lib"], c["test"]], base, head, {})
    assert n.nodes == (f"{c['test']}::{c['get']}",)


def test_junit_and_xunit_style_names_without_annotations():
    kt = b"package app\nclass AT {\n    fun testOne() { f() }\n    fun notATest() { f() }\n}\n"
    got, why = pick_fn_tests("app/AT.kt", kt, {"f"})
    assert (got, why) == (["app/AT.kt::testOne"], None)
