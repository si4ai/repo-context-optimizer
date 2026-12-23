"""Java edges from a spelled-out Class.forName (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".java")}


PLUG = {"src/main/java/com/acme/Plug.java": "package com.acme;\npublic class Plug {}\n",
        "src/main/java/com/acme/Tool.java": "package com.acme;\npublic class Tool {}\n"}


def test_class_for_name_with_a_literal_is_an_edge():
    files = {**PLUG, "src/main/java/app/Use.java": (
        'package app;\nclass Use { void f() throws Exception {\n'
        '  Class.forName("com.acme.Plug"); Class<?> t = Class . forName( "com.acme.Tool" , true, l);\n} }\n')}
    assert _edges(files)["src/main/java/app/Use.java"] == (
        "src/main/java/com/acme/Plug.java", "src/main/java/com/acme/Tool.java")


def test_a_nested_class_name_is_its_outer_class():
    files = {**PLUG, "u/Use.java": 'class Use { Object o = Class.forName("com.acme.Plug$Inner"); }\n'}
    assert _edges(files)["u/Use.java"] == ("src/main/java/com/acme/Plug.java",)


def test_only_a_spelled_out_in_repo_name_is_read():
    java = ('package j;\nclass Use { void f(String n) throws Exception {\n'
            '  Class.forName("com.acme." + n); Class.forName(n); Class.forName("com.other.Missing");\n'
            '  Class.forName("Plug");\n  // Class.forName("com.acme.Plug")\n'
            '  String s = "Class.forName(\\"com.acme.Plug\\")";\n} }\n')
    assert _edges({**PLUG, "j/Use.java": java})["j/Use.java"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**PLUG, "u/Use.java": 'class Use { Object o = Class.forName("com.acme.Plug"); }\n'}
    assert _edges(files) == _edges(files)
