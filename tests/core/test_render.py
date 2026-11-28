"""Markdown rendering (rco.core.render): one line per node, a word per language."""
from rco.core.model import Kind, Map, Node, Tree
from rco.core.render import map_markdown, node_line


def test_node_lines_use_the_language_function_word():
    f = Node(Kind.FUNCTION, "run", sig="(a)")
    assert node_line(f) == "def run(a)"
    assert node_line(f, "go") == "func run(a)"
    assert node_line(f, "java") == "run(a)"
    assert node_line(Node(Kind.SRCMODULE, "x.ts", attrs=(("lang", "ts"),))) == "module x.ts (ts)"


def test_map_markdown_ends_with_one_newline_and_names_the_sha():
    t = Tree("m", "", (), (Node(Kind.PYMODULE, "m", path="m.py", children=(Node(Kind.FUNCTION, "f", sig="()"),)),))
    md = map_markdown(Map("a" * 40, (t,)))
    assert md.startswith("# rco tree  (SHA=aaaaaaaaaaaa, modules=1)") and md.endswith("  def f()\n")
