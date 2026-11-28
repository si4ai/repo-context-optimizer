"""The frozen data model (rco.core.model): sort order, qualnames and walk keys."""
from rco.core.model import Kind, Node, Tree, node_key, node_sort_key, qualname, walk


def test_qualnames_join_with_a_dot_and_commands_with_a_space():
    assert qualname("", Node(Kind.FUNCTION, "f")) == "f"
    assert qualname("A", Node(Kind.METHOD, "m")) == "A.m"
    assert qualname("rco", Node(Kind.COMMAND, "pack")) == "rco pack"


def test_walk_drops_the_container_name_and_keeps_the_top_level_path():
    mod = Node(Kind.PYMODULE, "m", path="m.py",
               children=(Node(Kind.CLASS, "A", children=(Node(Kind.METHOD, "f"),)),))
    keys = [k for k, _ in walk(Tree("m", "", (), (mod,)))]
    assert keys == ["pymodule:m.py:m", "class:m.py:A", "method:m.py:A.f"]
    assert node_key("p", "q", Kind.FIELD) == "field:p:q"


def test_kind_declaration_order_is_the_sort_order():
    nodes = [Node(Kind.FUNCTION, "b"), Node(Kind.CLASS, "z"), Node(Kind.FUNCTION, "a")]
    assert [n.name for n in sorted(nodes, key=node_sort_key)] == ["z", "a", "b"]
