"""Shared package-family helpers (rco.lang.resolve_package)."""
from rco.lang.resolve_package import nearest_dir_key, pick_nearest, source_root


def test_source_root_strips_the_package_path():
    assert source_root("src/main/java/a/b", "a/b") == "src/main/java"
    assert source_root("a/b", "a/b") == ""
    assert source_root("src/foo", "") == "src/foo"
    assert source_root(".", "") == "."


def test_pick_nearest_keeps_every_winner_of_a_tie_sorted():
    assert pick_nearest(["only"], lambda c: (0,)) == ["only"]
    hits = ["b/x", "a/x", "a/y"]
    assert pick_nearest(hits, lambda c: (c[0] != "a",)) == ["a/x", "a/y"]
    assert nearest_dir_key("a/b", "a")("a") < nearest_dir_key("a/b", "a")("z")
