"""Java import edges (rco.lang.java.edges), card 1362."""
from rco.core import imports
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".java")}


def test_import_resolves_under_a_maven_source_root():
    g = _edges({
        "m/src/main/java/com/acme/util/Strings.java": "package com.acme.util;\npublic class Strings {}\n",
        "m/src/main/java/com/acme/app/Main.java": (
            "package com.acme.app;\nimport com.acme.util.Strings;\nimport java.util.List;\n"
            "public class Main { Strings s; }\n"),
    })
    assert g["m/src/main/java/com/acme/app/Main.java"] == ("m/src/main/java/com/acme/util/Strings.java",)
    assert g["m/src/main/java/com/acme/util/Strings.java"] == ()


def test_import_works_with_any_source_root_not_just_maven():
    g = _edges({"src/p/A.java": "package p;\npublic class A {}\n",
                "src/q/B.java": "package q;\nimport p.A;\nclass B {}\n"})
    assert g["src/q/B.java"] == ("src/p/A.java",)


def test_the_importers_own_root_wins_over_a_twin_in_another_root():
    files = {"android/lib/src/p/A.java": "package p;\npublic class A {}\n",
             "lib/src/p/A.java": "package p;\npublic class A {}\n",
             "lib/src/q/B.java": "package q;\nimport p.A;\nclass B {}\n",
             "android/lib/src/q/B.java": "package q;\nimport p.A;\nclass B {}\n",
             "lib-tests/test/q/BTest.java": "package q;\nimport p.A;\nclass BTest {}\n"}
    g = _edges(files)
    assert g["lib/src/q/B.java"] == ("lib/src/p/A.java",)
    assert g["android/lib/src/q/B.java"] == ("android/lib/src/p/A.java",)
    assert g["lib-tests/test/q/BTest.java"] == ("lib/src/p/A.java",)  # nearest name, not first sorted


def test_static_nested_and_wildcard_imports():
    g = _edges({
        "s/p/A.java": "package p;\npublic class A { public static int f() { return 1; } public static class In {} }\n",
        "s/p/B.java": "package p;\npublic class B {}\n",
        "s/p/C.java": "package p;\npublic class C {}\n",
        "s/q/U1.java": "package q;\nimport static p.A.f;\nclass U1 {}\n",
        "s/q/U2.java": "package q;\nimport p.A.In;\nclass U2 {}\n",
        "s/q/U3.java": "package q;\nimport p.*;\nclass U3 { B b; }\n",
        "s/q/U4.java": "package q;\nimport p.A.*;\nclass U4 {}\n",
    })
    assert g["s/q/U1.java"] == ("s/p/A.java",)
    assert g["s/q/U2.java"] == ("s/p/A.java",)
    assert g["s/q/U3.java"] == ("s/p/B.java",)  # only the class of p the file names
    assert g["s/q/U4.java"] == ("s/p/A.java",)


def test_same_package_use_counts_without_an_import_and_comments_do_not():
    g = _edges({
        "s/p/A.java": "package p;\nclass A {}\n",
        "s/p/B.java": "package p;\nclass B { A a; }\n",
        "s/p/C.java": "package p;\n// A\n/* A */\nclass C { String s = \"A\"; }\n",
        "s/q/D.java": "package q;\n// import p.A;\nclass D {}\n",
    })
    assert g["s/p/B.java"] == ("s/p/A.java",)
    assert g["s/p/C.java"] == () and g["s/q/D.java"] == ()


def test_same_package_under_another_source_root_counts_too():
    g = _edges({
        "m/src/main/java/com/acme/app/Main.java": "package com.acme.app;\npublic class Main {}\n",
        "m/src/main/java/com/acme/app/SideAid.java": "package com.acme.app;\nclass SideAid {}\n",
        "m/src/test/java/com/acme/app/MainTest.java":
            "package com.acme.app;\nclass MainTest { void t() { Main.main(); } }\n",
        "m/src/test/java/com/acme/other/StrayOne.java": "package com.acme.other;\nclass StrayOne { Main m; }\n",
    })
    assert g["m/src/test/java/com/acme/app/MainTest.java"] == ("m/src/main/java/com/acme/app/Main.java",)
    assert g["m/src/test/java/com/acme/other/StrayOne.java"] == ()  # another package: needs an import


def test_a_one_segment_package_does_not_match_an_unrelated_directory_of_the_same_name():
    g = _edges({
        "s/util/Tool.java": "package util;\npublic class Tool {}\n",
        "x/y/util/Tool.java": "package other.util;\npublic class Tool {}\n",
        "x/y/util/ToolB.java": "package other.util;\npublic class ToolB {}\n",
        "t/util/ToolTest.java": "package util;\nclass ToolTest { Tool t; ToolB g; }\n",
    })
    assert g["t/util/ToolTest.java"] == ("s/util/Tool.java",)
    # no real edge is lost: a file whose package line says util counts wherever it sits
    k = _edges({"odd/MovedOne.java": "package util;\npublic class MovedOne {}\n",
                "t/util/UsesMoved.java": "package util;\nclass UsesMoved { MovedOne m; }\n"})
    assert k["t/util/UsesMoved.java"] == ("odd/MovedOne.java",)
    h = _edges({
        "s/util/Tool.java": "package util;\npublic class Tool {}\n",
        "x/y/util/ToolB.java": "package other.util;\npublic class ToolB {}\n",
        "u/WildOne.java": "package u;\nimport util.*;\nclass WildOne { Tool t; ToolB g; }\n",
    })
    assert h["u/WildOne.java"] == ("s/util/Tool.java",)


def test_files_without_a_package_line_share_the_default_package_across_roots():
    g = _edges({
        "m/src/main/java/CalcOne.java": "public class CalcOne { int add(int a, int b) { return a + b; } }\n",
        "m/src/test/java/CalcOneTest.java": "class CalcOneTest { void t() { new CalcOne().add(1, 2); } }\n",
        "m/src/main/java/p/Other.java": "package p;\npublic class Other {}\n",
        "m/src/test/java/q/QuietOne.java": "package q;\nclass QuietOne { CalcOne c; Other o; }\n",
    })
    assert g["m/src/test/java/CalcOneTest.java"] == ("m/src/main/java/CalcOne.java",)
    assert g["m/src/test/java/q/QuietOne.java"] == ()  # a named package cannot see the default one


def test_twins_that_tie_all_stay():
    g = _edges({
        "src/p/A.java": "package p;\npublic class A {}\n",
        "android/src/p/A.java": "package p;\npublic class A {}\n",
        "x/p/B.java": "package p;\nclass B { A a; }\n",
        "y/q/C.java": "package q;\nimport p.A;\nclass C {}\n",
    })
    assert g["x/p/B.java"] == ("android/src/p/A.java", "src/p/A.java")
    assert g["y/q/C.java"] == ("android/src/p/A.java", "src/p/A.java")


def test_a_twin_root_picks_its_own_copy_for_a_same_package_class_in_another_root():
    g = _edges({
        "guava/src/p/Strings.java": "package p;\npublic class Strings {}\n",
        "android/guava/src/p/Strings.java": "package p;\npublic class Strings {}\n",
        "guava-tests/test/p/StringsTest.java": "package p;\nclass StringsTest { Strings a; }\n",
        "android/guava-tests/test/p/StringsTest.java": "package p;\nclass StringsTest { Strings a; }\n",
    })
    assert g["guava-tests/test/p/StringsTest.java"] == ("guava/src/p/Strings.java",)
    assert g["android/guava-tests/test/p/StringsTest.java"] == ("android/guava/src/p/Strings.java",)


def test_an_explicit_import_shadows_the_same_package_name():
    g = _edges({"s/p/List.java": "package p;\nclass List {}\n",
                "s/o/List.java": "package o;\npublic class List {}\n",
                "s/p/U.java": "package p;\nimport o.List;\nclass U { List l; }\n"})
    assert g["s/p/U.java"] == ("s/o/List.java",)


def test_file_graph_includes_java_and_ignores_it_when_absent():
    files = {"s/p/A.java": b"package p;\npublic class A {}\n",
             "s/q/B.java": b"package q;\nimport p.A;\nclass B {}\n"}
    assert imports.file_graph(sorted(files), files)["s/q/B.java"] == ("s/p/A.java",)
