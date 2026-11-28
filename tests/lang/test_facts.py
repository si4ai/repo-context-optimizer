"""Repo facts and the path helpers the edge rules share (rco.lang.facts)."""
from rco.core.edges import repo_facts
from rco.lang.facts import RepoFacts, _common_dirs, _norm, _token_overlap


def test_norm_keeps_paths_inside_the_repo_only():
    assert _norm("./a/../b/c.js") == "b/c.js"
    assert _norm("../x") is None and _norm("/etc/x") is None and _norm("..") is None


def test_common_dirs_and_token_overlap_rank_twins():
    assert _common_dirs("a/b/c", "a/b/d") == 2 and _common_dirs("x", "y") == 0
    assert _token_overlap("guava/src", "guava-tests/test") == 1 / 4
    assert _token_overlap("", "") == 1.0


def test_an_empty_repo_has_empty_facts_for_every_language():
    f = repo_facts(frozenset(), {})
    assert f == RepoFacts(frozenset())
