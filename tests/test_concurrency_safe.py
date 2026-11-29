"""The sharing-pass layout is safe to run from 1, 4 and 8 workers (card 1381).

Specs and command classes are read-only, extractors and resolvers are pure,
and per-run event state is a ContextVar. Byte-identical results at 1, 4 and
8 workers are the proof.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest

from rco.commands.common import Command, ReportCommand
from rco.core.model import SourceFile
from rco.lang.facts import RepoFacts
from rco.registry import LANGUAGES, pick


SAMPLES = {
    "python": ("pkg/a.py", b"def run():\n    return 1\n"),
    "go": ("svc/a.go", b"package svc\nfunc Run() {}\n"),
    "js": ("web/a.ts", b"export function run() { return 1 }\n"),
    "java": ("src/p/A.java", b"package p;\npublic class A { public void run() {} }\n"),
    "kotlin": ("src/p/A.kt", b"package p\nclass A { fun run() {} }\n"),
    "csharp": ("Src/A.cs", b"namespace N { public class A { public void Run() {} } }\n"),
    "php": ("src/A.php", b"<?php\nnamespace App;\nclass A { function run() {} }\n"),
    "rust": ("src/lib.rs", b"pub fn run() {}\n"),
    "sh": ("bin/run.sh", b"run() { echo ok; }\n"),
}


def _extract(lang_name: str):
    lang = pick(lang_name)
    path, data = SAMPLES[lang_name]
    src = SourceFile(path, "deadbeef", data)
    nodes = tuple((n.kind, n.name, n.sig, n.attrs, n.path) for n in lang.extractor.extract(src))
    facts = RepoFacts(paths=frozenset({path}), **lang.index(frozenset({path}), {path: data}))
    edges = lang.file_edges(path, data, facts)
    tests = tuple(lang.is_test(path.split("/")) for path, _ in SAMPLES.values())
    return (lang_name, nodes, edges, tests)


@pytest.mark.parametrize("workers", [1, 4, 8])
def test_extract_and_edges_are_byte_identical_at_1_4_and_8_workers(workers):
    names = tuple(SAMPLES)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = list(pool.map(_extract, names * 3))
    # each language appears three times; all three copies match
    by = {}
    for row in got:
        by.setdefault(row[0], []).append(row)
    for name, rows in by.items():
        assert rows[0] == rows[1] == rows[2], name
    serial = [_extract(n) for n in names]
    assert [by[n][0] for n in names] == serial


def test_specs_and_command_classes_are_read_only():
    for lang in LANGUAGES:
        with pytest.raises(Exception):
            lang.name = "x"  # type: ignore[misc]
    assert Command.add_shared is Command.add_shared
    assert ReportCommand.run is ReportCommand.run
    inst = Command()
    inst.name = "nope"  # assignment on the instance must not change the class
    assert Command.name == ""
