"""The JVM class lookup Java and Kotlin share (rco.lang.jvm)."""
from rco.core.edges import repo_facts
from rco.lang.jvm import _java_class, _java_pick, _kt_lookup


def test_java_pick_prefers_its_own_root_then_the_nearest_and_ties_all_stay():
    hits = ["android/src/a/B.java", "guava/src/a/B.java"]
    assert _java_pick(hits, "guava/src", "guava/src/a", len("a/B.java")) == ["guava/src/a/B.java"]
    assert _java_pick(["x/a/B.java", "y/a/B.java"], "z", "z/a", len("a/B.java")) == \
        ["x/a/B.java", "y/a/B.java"]


def test_a_class_is_found_in_java_and_in_kotlin():
    files = {"src/p/A.java": b"package p;\npublic class A {}\n",
             "src/q/K.kt": b"package q\nclass K\n"}
    f = repo_facts(frozenset(files), files)
    assert _java_class("p.A", f, "src", "src/x") == ["src/p/A.java"]
    assert _kt_lookup(["q", "K"], f, "src", "src/x") == ["src/q/K.kt"]
