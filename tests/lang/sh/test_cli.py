"""tests for shell getopts cli extraction."""
from rco.core.model import SourceFile
from rco.lang.sh.cli import ShellCliExtractor


def _read(text: str, path: str = "bin/run.sh"):
    return ShellCliExtractor().extract(SourceFile(path, "b", text.encode()))


def test_extracts_getopts_short_flags():
    src = '''#!/usr/bin/env bash
while getopts ":vf:h" opt; do
    case "$opt" in
        v) VERBOSE=1 ;;
        f) FILE="$OPTARG" ;;
    esac
done
'''
    nodes = _read(src)
    assert len(nodes) == 1 and nodes[0].kind == "command"
    flags = [c.name for c in nodes[0].children if c.kind == "flag"]
    assert "-v" in flags
    assert "-f" in flags
    assert "-h" in flags


def test_returns_empty_for_plain_script():
    assert _read("echo hello\n", "bin/noop.sh") == []
