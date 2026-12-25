"""Language-parity wave 1: component script narrowing, interpolation names, bats tests, Java on fn_nodes.

Test selection is recall-biased: where the match by name is unsure, the test file runs whole
rather than risk dropping a test that fails.
"""
import pytest

from rco.ci.fn_nodes import is_fn_file, is_fn_test
from rco.ci.nodes import select_nodes
from rco.core import refs
from rco.core.model import Map

OUTSIDE_WHY = "a change outside any function reaches it"
UNSURE_WHY = "dynamic dispatch or a computed source path may reach a change by no name"


def _sel(changed, tests, base, head, files=None):
    return select_nodes(list(changed), list(tests), list(files or base), base, head, {})


# --- Vue, Svelte and Astro -------------------------------------------------------------------

JS_TEST = (b'import { fmt } from "./Widget"\nimport Widget from "./Widget"\n'
           b'test("formats", () => { fmt(1) })\ntest("renders", () => { mount(Widget) })\n')
COMPONENTS = {
    "vue": (b'<template>\n  <p>{{ label(x) }}</p>\n</template>\n<script>\n'
             b'export function label(x) { return x }\nexport function fmt(x) { return x.trim() }\n'
             b'function helper(x) { return fmt(x) }\n</script>\n', "vue"),
    "svelte": (b'<script>\nexport function label(x) { return x }\n'
               b'export function fmt(x) { return x.trim() }\nfunction helper(x) { return fmt(x) }\n'
               b'</script>\n<p>{label(x)}</p>\n', "svelte"),
    "astro": (b'---\nexport function label(x) { return x }\nexport function fmt(x) { return x.trim() }\n'
              b'function helper(x) { return fmt(x) }\n---\n<p>{label(x)}</p>\n', "astro"),
}


def _comp(kind, comp, test=JS_TEST, head_comp=None):
    path = f"src/Widget.{COMPONENTS[kind][1]}"
    base = {path: comp, "src/Widget.test.js": test}
    head = {**base, path: comp if head_comp is None else head_comp}
    return _sel([path], ["src/Widget.test.js"], base, head)


@pytest.mark.parametrize("kind", COMPONENTS)
def test_a_changed_script_function_the_markup_cannot_reach_narrows_to_the_tests_that_name_it(kind):
    comp = COMPONENTS[kind][0]
    n = _comp(kind, comp, head_comp=comp.replace(b"return x.trim()", b"return x.trim().toLowerCase()"))
    assert n.nodes == ("src/Widget.test.js::formats",)
    assert n.whole == ()


@pytest.mark.parametrize("kind", COMPONENTS)
def test_a_changed_script_function_the_markup_names_runs_the_component_tests_whole(kind):
    comp = COMPONENTS[kind][0]
    n = _comp(kind, comp, head_comp=comp.replace(b"return x }", b"return x + 1 }"))
    assert n.nodes == ("src/Widget.test.js",)
    assert n.whole == (("src/Widget.test.js", OUTSIDE_WHY),)


def test_a_changed_script_function_called_from_the_markup_through_a_helper_runs_whole():
    comp = COMPONENTS["vue"][0].replace(b"{{ label(x) }}", b"{{ helper(x) }}")
    n = _comp("vue", comp, head_comp=comp.replace(b"return x.trim()", b"return x.trim().toLowerCase()"))
    assert n.nodes == ("src/Widget.test.js",)
    assert n.whole == (("src/Widget.test.js", OUTSIDE_WHY),)


@pytest.mark.parametrize("kind", COMPONENTS)
def test_a_markup_change_runs_the_component_tests_whole(kind):
    comp = COMPONENTS[kind][0]
    n = _comp(kind, comp, head_comp=comp.replace(b"<p>", b"<b>").replace(b"</p>", b"</b>"))
    assert n.nodes == ("src/Widget.test.js",)
    assert n.whole == (("src/Widget.test.js", OUTSIDE_WHY),)


def test_a_component_script_change_outside_its_functions_runs_whole():
    comp = COMPONENTS["svelte"][0]
    n = _comp("svelte", comp, head_comp=comp.replace(b"<script>", b"<script>\nlet count = 0"))
    assert n.nodes == ("src/Widget.test.js",)
    assert n.whole == (("src/Widget.test.js", OUTSIDE_WHY),)


def test_an_unclosed_script_block_is_ambiguous_and_runs_whole():
    comp = COMPONENTS["vue"][0].replace(b"</script>", b"")
    n = _comp("vue", comp, head_comp=comp.replace(b"return x.trim()", b"return x.trim().toLowerCase()"))
    assert n.nodes == ("src/Widget.test.js",)


def test_a_change_spreads_through_a_component_helper_to_the_tests_that_name_the_helper():
    comp = (b'<template><p>static</p></template>\n<script>\nexport function fmt(x) { return x.trim() }\n'
            b'export function wrap(x) { return fmt(x) }\n</script>\n')
    test = b'import { wrap } from "./Widget.vue"\ntest("wraps", () => { wrap(1) })\ntest("other", () => { z() })\n'
    n = _comp("vue", comp, test=test, head_comp=comp.replace(b"return x.trim()", b"return x.trim() + 1"))
    assert n.nodes == ("src/Widget.test.js::wraps",)


# --- Ruby and Swift interpolations ------------------------------------------------------------

RB_LIB = b'class Store\n  def get(key)\n    key\n  end\n  def put(key)\n  end\nend\n'
RB_LIB2 = RB_LIB.replace(b"    key\n", b"    key.to_s\n")
SW_LIB = b'struct Store {\n    func get(_ key: String) -> String { return key }\n    func put(_ key: String) {}\n}\n'
SW_LIB2 = SW_LIB.replace(b"return key }", b'return key + "" }')


def test_a_ruby_test_that_names_a_change_only_in_an_interpolation_is_selected():
    a = b'describe Store do\n  it "gets a key" do\n    puts "got #{Store.new.get(\\"k\\")}"\n  end\nend\n'
    b = b'describe Store do\n  it "gets directly" do\n    Store.new.get("k")\n  end\n  it "puts" do\n    Store.new.put("k")\n  end\nend\n'
    base = {"lib/store.rb": RB_LIB, "spec/a_spec.rb": a, "spec/b_spec.rb": b}
    n = _sel(["lib/store.rb"], ["spec/a_spec.rb", "spec/b_spec.rb"], base, {**base, "lib/store.rb": RB_LIB2})
    assert "spec/a_spec.rb::gets a key" in n.nodes
    assert "spec/b_spec.rb::gets directly" in n.nodes
    assert "spec/b_spec.rb::puts" not in n.nodes


def test_a_swift_test_that_names_a_change_only_in_an_interpolation_is_selected():
    a = b'final class ATests: XCTestCase {\n    func testGet() { print("got \\\\(Store().get(\\"k\\"))") }\n}\n'
    b = (b'final class BTests: XCTestCase {\n    func testGet() { _ = Store().get("k") }\n'
         b'    func testPut() { Store().put("k") }\n}\n')
    base = {"Sources/Store.swift": SW_LIB, "Tests/ATests.swift": a, "Tests/BTests.swift": b}
    n = _sel(["Sources/Store.swift"], ["Tests/ATests.swift", "Tests/BTests.swift"], base,
             {**base, "Sources/Store.swift": SW_LIB2})
    assert "Tests/ATests.swift::testGet" in n.nodes
    assert "Tests/BTests.swift::testGet" in n.nodes
    assert "Tests/BTests.swift::testPut" not in n.nodes


def test_a_ruby_helper_that_calls_only_in_an_interpolation_carries_the_change():
    helper = b'def shown(k)\n  "got #{get(k)}"\nend\n'
    test = b'describe Store do\n  it "shows" do\n    shown("k")\n  end\n  it "puts" do\n    put("k")\n  end\nend\n'
    base = {"lib/store.rb": RB_LIB, "lib/shown.rb": helper, "spec/s_spec.rb": test}
    n = _sel(["lib/store.rb"], ["spec/s_spec.rb"], base, {**base, "lib/store.rb": RB_LIB2})
    assert n.nodes == ("spec/s_spec.rb::shows",)


def test_a_plain_string_still_names_nothing():
    test = b'describe Store do\n  it "mentions" do\n    puts "get"\n  end\n  it "gets" do\n    get("k")\n  end\nend\n'
    base = {"lib/store.rb": RB_LIB, "spec/s_spec.rb": test}
    n = _sel(["lib/store.rb"], ["spec/s_spec.rb"], base, {**base, "lib/store.rb": RB_LIB2})
    assert n.nodes == ("spec/s_spec.rb::gets",)


def test_references_inside_interpolations_are_callers():
    rb = {"lib/store.rb": b"def get(key)\n  key\nend\n",
          "lib/show.rb": b'require_relative "store"\ndef show(k)\n  "got #{get(k)}"\nend\n'}
    got = refs.references([refs.Target("lib/store.rb", "get")], Map(sha="x", trees=()), rb, None, None)
    assert "lib/show.rb:3" in got[refs.Target("lib/store.rb", "get")]
    sw = {"Sources/App/Store.swift": b"public func fetch(_ k: String) -> String { return k }\n",
          "Sources/App/Show.swift": b'func show(_ k: String) -> String { return "got \\\\(fetch(k))" }\n'}
    got = refs.references([refs.Target("Sources/App/Store.swift", "fetch")], Map(sha="x", trees=()), sw,
                          None, None)
    assert "Sources/App/Show.swift:1" in got[refs.Target("Sources/App/Store.swift", "fetch")]


def test_swift_calls_inside_interpolations_are_in_the_call_index():
    from rco.prose.derive.call_index import _src_calls
    sw = (b'struct Store {\n    func show(_ key: String) -> String { return "got \\\\(get(key))" }\n'
          b'    func get(_ key: String) -> String { return key }\n}\n')
    assert _src_calls("Sources/Store.swift", sw, ["show", "get"])["show"] == {"get"}


# --- shell and bats ---------------------------------------------------------------------------

SH_LIB = b'get_key() {\n  echo "$1"\n}\nput_key() {\n  echo x\n}\n'
SH_LIB2 = SH_LIB.replace(b'echo "$1"', b'echo "$1$1"')
BATS = (b'#!/usr/bin/env bats\n@test "gets a key" {\n  run get_key k\n}\n'
        b'@test "puts a key" {\n  run put_key k\n}\n')


def test_a_changed_shell_function_selects_only_the_bats_test_that_calls_it():
    base = {"lib/store.sh": SH_LIB, "tests/store.bats": BATS}
    n = _sel(["lib/store.sh"], ["tests/store.bats"], base, {**base, "lib/store.sh": SH_LIB2})
    assert n.nodes == ("tests/store.bats::gets a key",)
    assert n.whole == ()


def test_a_changed_shell_function_selects_only_the_test_function_of_a_shell_test_script():
    test = b'#!/bin/sh\ntest_get() {\n  get_key k\n}\ntest_put() {\n  put_key k\n}\n'
    base = {"lib/store.sh": SH_LIB, "tests/test_store.sh": test}
    n = _sel(["lib/store.sh"], ["tests/test_store.sh"], base, {**base, "lib/store.sh": SH_LIB2})
    assert n.nodes == ("tests/test_store.sh::test_get",)


def test_a_changed_bats_test_is_selected_alone():
    base = {"lib/store.sh": SH_LIB, "tests/store.bats": BATS}
    head = {**base, "tests/store.bats": BATS.replace(b"run get_key k", b"run get_key kk")}
    n = _sel(["tests/store.bats"], ["tests/store.bats"], base, head)
    assert n.nodes == ("tests/store.bats::gets a key",)


@pytest.mark.parametrize("line", [b'  cmd=get_key\n  run $cmd k\n', b'  eval "get_key k"\n',
                                  b'  source "$LIB"\n'])
def test_dynamic_dispatch_or_a_computed_source_runs_the_bats_file_whole(line):
    test = BATS.replace(b"  run get_key k\n", line)
    base = {"lib/store.sh": SH_LIB, "tests/store.bats": test}
    n = _sel(["lib/store.sh"], ["tests/store.bats"], base, {**base, "lib/store.sh": SH_LIB2})
    assert n.nodes == ("tests/store.bats",)
    assert n.whole == (("tests/store.bats", UNSURE_WHY),)


def test_a_changed_shell_hook_runs_the_bats_file_whole():
    test = b'setup() {\n  load lib\n}\n' + BATS
    base = {"lib/store.sh": SH_LIB, "tests/store.bats": test}
    head = {**base, "tests/store.bats": test.replace(b"  load lib\n", b"  load lib\n  export A=1\n")}
    n = _sel(["tests/store.bats"], ["tests/store.bats"], base, head)
    assert n.nodes == ("tests/store.bats",)


def test_shell_files_are_function_files_and_powershell_runs_whole():
    assert is_fn_file("lib/store.sh") and is_fn_test("tests/store.bats")
    ps = b'function Get-Key { param($k) $k }\n'
    test = b'function Test-Get { Get-Key 1 }\n'
    base = {"lib/store.ps1": ps, "tests/store.tests.ps1": test}
    n = _sel(["lib/store.ps1"], ["tests/store.tests.ps1"], base,
             {**base, "lib/store.ps1": ps.replace(b"$k }", b"$k$k }")})
    assert n.nodes == ("tests/store.tests.ps1",)


# --- Java on the shared fn_nodes rule ---------------------------------------------------------

JV_LIB = b"package app;\npublic class Store {\n    String get(String key) { return key; }\n    void put(String key) {}\n}\n"


def test_a_changed_package_private_java_method_narrows_to_the_test_that_names_it():
    test = (b"package app;\npublic class StoreTest {\n    @Test\n    void getsKey() { new Store().get(\"k\"); }\n"
            b"    @Test\n    void putsKey() { new Store().put(\"k\"); }\n}\n")
    base = {"app/Store.java": JV_LIB, "app/StoreTest.java": test}
    head = {**base, "app/Store.java": JV_LIB.replace(b"return key;", b'return key + "";')}
    n = _sel(["app/Store.java"], ["app/StoreTest.java"], base, head)
    assert n.nodes == ("app/StoreTest.java::getsKey",)
    assert is_fn_test("app/StoreTest.java") and is_fn_file("app/Store.java")


def test_a_changed_java_fixture_hook_runs_the_test_file_whole():
    test = (b"package app;\npublic class StoreTest {\n    @BeforeEach\n    void init() { reset(); }\n"
            b"    @Test\n    void getsKey() { new Store().get(\"k\"); }\n}\n")
    base = {"app/StoreTest.java": test}
    head = {"app/StoreTest.java": test.replace(b"reset();", b"reset(); clear();")}
    n = _sel(["app/StoreTest.java"], ["app/StoreTest.java"], base, head)
    assert n.nodes == ("app/StoreTest.java",)
