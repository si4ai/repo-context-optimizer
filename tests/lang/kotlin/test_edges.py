"""Kotlin import edges (rco.lang.kotlin.edges), card 1364."""
from rco.core import imports
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith((".kt", ".java"))}


def test_import_resolves_by_package_line_not_folder():
    g = _edges({
        "m/lib/Anywhere.kt": "package b.util\nclass Strings\nfun shout() {}\n",
        "m/app/Main.kt": "package a\nimport b.util.Strings\nclass Main { val s: Strings? = null }\n",
        "m/app/Fun.kt": "package a\nimport b.util.shout\nfun f() = shout()\n",
    })
    assert g["m/app/Main.kt"] == ("m/lib/Anywhere.kt",)
    assert g["m/app/Fun.kt"] == ("m/lib/Anywhere.kt",)


def test_alias_wildcard_nested_and_comment_imports():
    g = _edges({
        "l/S.kt": "package b\nobject Strings { class Inner }\nclass Tool\nclass Spare\n",
        "a/One.kt": "package a\nimport b.Strings as S\nclass One\n",
        "a/Two.kt": "package a\nimport b.*\nclass Two { val t = Tool() }\n",
        "a/Three.kt": "package a\nimport b.Strings.Inner\nclass Three\n",
        "a/Four.kt": "package a\n// import b.Strings\nclass Four\n",
    })
    assert g["a/One.kt"] == ("l/S.kt",) and g["a/Two.kt"] == ("l/S.kt",)
    assert g["a/Three.kt"] == ("l/S.kt",) and g["a/Four.kt"] == ()


def test_same_package_in_another_source_root_counts_and_other_packages_need_an_import():
    g = _edges({
        "m/src/main/kotlin/a/Calc.kt": "package a\nclass Calc { fun add(x: Int) = x }\n",
        "m/src/test/kotlin/a/CalcTest.kt": "package a\nclass CalcTest { val c = Calc() }\n",
        "m/src/test/kotlin/z/Other.kt": "package z\nclass Other { val c = Calc() }\n",
    })
    assert g["m/src/test/kotlin/a/CalcTest.kt"] == ("m/src/main/kotlin/a/Calc.kt",)
    assert g["m/src/test/kotlin/z/Other.kt"] == ()


def test_kotlin_and_java_see_each_other_and_twins_that_tie_all_stay():
    g = _edges({
        "j/p/Old.java": "package p;\npublic class Old { New n; }\n",
        "k/p/New.kt": "package p\nclass New { val o: Old? = null }\n",
        "k2/q/User.kt": "package q\nimport p.Old\nimport p.New\nclass User\n",
        "c/src/commonMain/p/Dup.kt": "package p\nexpect class Dup\n",
        "c/src/jvmMain/p/Dup.kt": "package p\nactual class Dup\n",
        "x/p/Use.kt": "package p\nclass Use { val d: Dup? = null }\n",
    })
    assert g["j/p/Old.java"] == ("k/p/New.kt",)
    assert g["k/p/New.kt"] == ("j/p/Old.java",)
    assert g["k2/q/User.kt"] == ("j/p/Old.java", "k/p/New.kt")
    assert g["x/p/Use.kt"] == ("c/src/commonMain/p/Dup.kt", "c/src/jvmMain/p/Dup.kt")


def test_file_graph_includes_kotlin_and_ignores_it_when_absent():
    files = {"s/p/A.kt": b"package p\nclass A\n", "s/q/B.kt": b"package q\nimport p.A\nclass B\n"}
    assert imports.file_graph(sorted(files), files)["s/q/B.kt"] == ("s/p/A.kt",)


def test_a_java_file_imports_a_kotlin_class_from_another_package_by_name_and_by_star():
    g = _edges({
        "k/b/Greeter.kt": "package b\nclass Greeter { fun hi() {} }\n",
        "k/b/Other.kt": "package b\nclass Other\n",
        "j/a/ByName.java": "package a;\nimport b.Greeter;\nclass ByName { Greeter g; Other o; }\n",
        "j/a/ByStar.java": "package a;\nimport b.*;\nclass ByStar { Other o; }\n",
        "j/a/Nothing.java": "package a;\nclass Nothing { Greeter g; }\n",
    })
    assert g["j/a/ByName.java"] == ("k/b/Greeter.kt",)  # Other is not imported, so not seen
    assert g["j/a/ByStar.java"] == ("k/b/Other.kt",)
    assert g["j/a/Nothing.java"] == ()


def test_java_sees_top_level_functions_through_the_file_facade():
    g = _edges({
        "k/b/Fac.kt": "package b\nfun twice(x: Int) = x * 2\n",
        "k/b/Named.kt": '@file:JvmName("Util")\npackage b\nfun thrice(x: Int) = x * 3\n',
        "k/b/OnlyClass.kt": "package b\nclass OnlyClass\n",
        "j/a/Use.java": "package a;\nimport b.FacKt;\nimport b.Util;\nclass Use { int n = FacKt.twice(1) + Util.thrice(1); }\n",
        "j/a/NoFacade.java": "package a;\nimport b.OnlyClassKt;\nclass NoFacade {}\n",
        "k/b/Same.java": "package b;\nclass Same { int n = FacKt.twice(1); }\n",
    })
    assert g["j/a/Use.java"] == ("k/b/Fac.kt", "k/b/Named.kt")
    assert g["j/a/NoFacade.java"] == ()
    assert g["k/b/Same.java"] == ("k/b/Fac.kt",)
