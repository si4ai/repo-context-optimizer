"""tests for c and c++ getopt and getopt_long cli extraction."""
from rco.core.model import SourceFile
from rco.lang.c.cli import CCliExtractor


def _read(text: str, path: str = "src/main.c"):
    return CCliExtractor().extract(SourceFile(path, "b", text.encode()))


def test_extracts_getopt_short_flags_and_getopt_long_options():
    src = '''#include <getopt.h>
static struct option long_options[] = {
    {"verbose", no_argument, 0, 'v'},
    {"output", required_argument, 0, 'o'},
    {0, 0, 0, 0}
};
int main(int argc, char **argv) {
    while (getopt_long(argc, argv, "vo:h", long_options, NULL) != -1) {}
    return 0;
}
'''
    nodes = _read(src)
    assert len(nodes) == 1 and nodes[0].kind == "command"
    flags = {c.name: dict(c.attrs) for c in nodes[0].children if c.kind == "flag"}
    assert "--verbose" in flags
    assert "--output" in flags
    assert "-h" in flags


def test_returns_empty_when_no_getopt_present():
    assert _read("int add(int a, int b) { return a + b; }\n", "src/lib.c") == []
