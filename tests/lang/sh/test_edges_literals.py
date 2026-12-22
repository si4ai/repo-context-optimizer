"""Shell edges from scripts run by path (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".sh")}


LIB = {"scripts/a.sh": "echo a\n", "scripts/b.sh": "echo b\n", "ci/c.sh": "echo c\n", "scripts/not.txt": "", "lib.sh": ""}


def test_a_script_run_by_path_is_an_edge():
    run = ('#!/bin/sh\nbash scripts/a.sh\nsh -e ./scripts/b.sh arg\nif x; then\n  ./ci/c.sh\nfi\n'
           'set -e && ./lib.sh\nbash "$(dirname "$0")/lib.sh"\n')
    assert _edges({**LIB, "run.sh": run})["run.sh"] == ("ci/c.sh", "lib.sh", "scripts/a.sh", "scripts/b.sh")


def test_a_script_beside_the_caller_resolves_from_the_callers_directory():
    files = {**LIB, "scripts/run.sh": "bash a.sh\n./b.sh\n"}
    assert _edges(files)["scripts/run.sh"] == ("scripts/a.sh", "scripts/b.sh")


def test_only_a_spelled_out_in_repo_script_is_read():
    run = ('bash -c "./lib.sh"\nbash $d/a.sh\nbash scripts/not.txt\nbash scripts/missing.sh\nbash /abs/a.sh\n'
           'a.sh\necho ./lib.sh\n./scripts/not.txt\n# bash scripts/a.sh\necho "bash scripts/b.sh"\n')
    assert _edges({**LIB, "run.sh": run})["run.sh"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "run.sh": "bash scripts/a.sh\n./ci/c.sh\n"}
    assert _edges(files) == _edges(files)
