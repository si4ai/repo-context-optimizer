"""Kotlin edges from a spelled-out Class.forName (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith((".java", ".kt"))}


PLUG = {"src/main/java/com/acme/Plug.java": "package com.acme;\npublic class Plug {}\n",
        "src/main/kotlin/com/acme/Tool.kt": "package com.acme\nclass Tool\n"}


def test_kotlin_class_for_name_with_a_literal_is_an_edge():
    files = {**PLUG, "src/main/kotlin/app/Use.kt": (
        'package app\nfun f() { Class.forName("com.acme.Plug"); Class.forName( "com.acme.Tool" ) }\n')}
    assert _edges(files)["src/main/kotlin/app/Use.kt"] == (
        "src/main/java/com/acme/Plug.java", "src/main/kotlin/com/acme/Tool.kt")


def test_java_class_for_name_reaches_a_kotlin_class():
    files = {**PLUG, "src/main/java/app/Use.java": (
        'package app;\nclass Use { Object o = Class.forName("com.acme.Tool"); }\n')}
    assert _edges(files)["src/main/java/app/Use.java"] == ("src/main/kotlin/com/acme/Tool.kt",)


def test_only_a_spelled_out_in_repo_name_is_read():
    kotlin = ('package k\nfun f(n: String) {\n  Class.forName("com.acme.$n"); Class.forName("com.acme.${n}")\n'
              '  Class.forName("com.acme." + n); Class.forName(n); Class.forName("com.other.Missing")\n'
              '  // Class.forName("com.acme.Plug")\n  val s = "Class.forName(\\"com.acme.Plug\\")"\n}\n')
    assert _edges({**PLUG, "k/Use.kt": kotlin})["k/Use.kt"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**PLUG, "k/Use.kt": 'package k\nval c = Class.forName("com.acme.Plug")\n'}
    assert _edges(files) == _edges(files)
