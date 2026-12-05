"""Python extractor: shapes per the contract table, purity, parse errors."""
from rco.lang.python.extract import PythonExtractor
from rco.core.module_name import module_name
from rco.core.model import Kind, Node, SourceFile

EX = PythonExtractor()


def _one(src: str, path: str = "pkg/m.py") -> Node:
    (n,) = EX.extract(SourceFile(path, "0" * 40, src.encode()))
    return n


def _child(n: Node, name: str) -> Node:
    (c,) = [c for c in n.children if c.name == name]
    return c


def test_module_name():
    assert module_name("src/rco/lang/python/__init__.py") == "rco.lang.python"
    assert module_name("tools/x.py") == "tools.x"
    assert module_name("setup.py") == "setup"


def test_function_sig_and_defaults():
    m = _one("def f(a: int, b=1, c=g(), *, d: str = 'x' * 50) -> int:\n    return a\n")
    f = _child(m, "f")
    assert f.kind is Kind.FUNCTION
    assert f.sig == "(a: int, b=1, c=..., *, d: str=...) -> int"


def test_body_change_keeps_node_signature_change_moves_it():
    a = _one("def f(x: int) -> int:\n    return x\n")
    b = _one("def f(x: int) -> int:\n    y = x + 1\n    return y\n")
    c = _one("def f(x: int, y: int) -> int:\n    return x\n")
    assert _child(a, "f").shape() == _child(b, "f").shape()
    assert _child(a, "f").line_end != _child(b, "f").line_end
    assert _child(a, "f").shape() != _child(c, "f").shape()


def test_private_names_dropped_dunder_kept():
    m = _one("def _p(): pass\nclass C:\n    def __init__(self): pass\n    def _q(self): pass\n")
    assert [c.name for c in m.children] == ["C"]
    assert [c.name for c in _child(m, "C").children] == ["__init__"]


def test_async_decorators_constants_fields_exports():
    m = _one(
        "__all__ = ['f']\nN = 3\nlow = 1\n"
        "@dec\nasync def f(): pass\n"
        "class C(B):\n    x: int = 2\n    y: str\n"
    )
    f = _child(m, "f")
    assert dict(f.attrs) == {"async": "1", "decorators": "dec"}
    assert _child(m, "__all__").sig == '["f"]'
    assert dict(_child(m, "N").attrs) == {"value": "3"}
    assert "low" not in [c.name for c in m.children]
    c = _child(m, "C")
    assert c.sig == "(B)"
    assert dict(_child(c, "x").attrs) == {"value": "2"}
    assert _child(c, "y").sig == "str" and _child(c, "y").attrs == ()


def test_parse_error_is_a_file_node_not_an_exception():
    (n,) = EX.extract(SourceFile("pkg/bad.py", "0" * 40, b"def (:\n"))
    assert n == Node(Kind.FILE, "bad.py", "pkg/bad.py", attrs=(("error", "parse"),),
                     line_begin=1, line_end=1, module="pkg.bad")


def test_pure_same_input_same_output():
    src = SourceFile("pkg/m.py", "0" * 40, b'"""Doc."""\ndef f(a): pass\n')
    assert EX.extract(src) == EX.extract(src)


def test_nodes_carry_ast_line_ranges():
    src = "def f():\n    pass\n\n\n\nclass C: pass\n"
    n = _one(src)
    shifted = _one("\n\n\n\n" + src)
    f, c = _child(n, "f"), _child(n, "C")
    assert (f.line_begin, f.line_end) == (1, 2)
    assert (c.line_begin, c.line_end) == (6, 6)
    assert n.line_begin == 1 and n.line_end == 6
    sf, sc = _child(shifted, "f"), _child(shifted, "C")
    assert (sf.line_begin, sf.line_end) == (5, 6)
    assert (sc.line_begin, sc.line_end) == (10, 10)
    assert n != shifted


def test_literal_default_over_forty_chars_becomes_ellipsis():
    short = "'" + "a" * 38 + "'"          # 40 chars: kept
    long_ = "'" + "a" * 39 + "'"           # 41 chars: elided
    assert len(short) == 40 and len(long_) == 41
    f = _child(_one(f"def f(a={short}, b={long_}, c=1):\n    pass\n"), "f")
    assert f.sig == f"(a={short}, b=..., c=1)"


def _deep_file_is_parse_node(src: str):
    (n,) = EX.extract(SourceFile("pkg/deep.py", "0" * 40, src.encode()))
    end = src.count("\n") + (0 if src.endswith("\n") else 1)
    assert n == Node(Kind.FILE, "deep.py", "pkg/deep.py", attrs=(("error", "parse"),),
                     line_begin=1, line_end=end, module="pkg.deep")


def test_deep_annotation_is_a_file_node_not_recursion_error():
    _deep_file_is_parse_node("X: " + "a." * 1000 + "b = 1\n")


def test_deep_unary_in_signature_is_a_file_node():
    _deep_file_is_parse_node("def f(a: " + "-" * 500 + "1): pass\n")


def test_deep_decorator_and_base_are_file_nodes():
    _deep_file_is_parse_node("@" + "a." * 1000 + "b\ndef f(): pass\n")
    _deep_file_is_parse_node("class C(" + "a." * 1000 + "b): pass\n")


def test_nodes_default_module_to_the_path_name():
    n = _one("def f():\n    pass\n", "src/pkg/m.py")
    assert n.module == "pkg.m"
    assert _child(n, "f").module == "pkg.m"
    assert n.name == "pkg.m"


def test_module_header_overrides_the_path_name():
    n = _one("# module: custom.name\ndef f():\n    pass\n", "pkg/m.py")
    assert n.module == "custom.name"
    assert _child(n, "f").module == "custom.name"
    assert n.name == "pkg.m"  # the pymodule node's name stays the path


def test_module_header_after_a_shebang_still_counts():
    n = _one("#!/usr/bin/env python3\n# module: custom.name\ndef f():\n    pass\n")
    assert n.module == "custom.name"


def test_a_later_comment_is_not_a_module_header():
    n = _one('"""doc"""\n# module: custom.name\ndef f():\n    pass\n')
    assert n.module == "pkg.m"
    n = _one("def f():\n    # module: custom.name\n    pass\n")
    assert n.module == "pkg.m"


SHAPES_SRC = '''\
import enum
import dataclasses as dc
from typing import NamedTuple, Protocol, TypeAlias, TypedDict


class Color(enum.IntEnum):
    RED = 1
    green = 2
    _hidden = 3


class Sized(Protocol):
    def size(self) -> int: ...


@dc.dataclass(frozen=True)
class Point:
    x: int


class Pair(NamedTuple):
    first: int


class Opts(TypedDict):
    verbose: bool


class Plain:
    n: int


Number: TypeAlias = int | float
Ids: "TypeAlias" = list[int]
_Private: TypeAlias = int
type Maybe = int | None
'''


def _kind(n: Node) -> str:
    return dict(n.attrs).get("kind", "")


def test_class_shapes_are_named_by_kind():
    m = _one(SHAPES_SRC)
    got = {c.name: _kind(c) for c in m.children if c.kind is Kind.CLASS}
    assert got == {"Color": "enum", "Sized": "protocol", "Point": "struct", "Pair": "struct",
                   "Opts": "struct", "Plain": "", "Number": "alias", "Maybe": "alias"}


def test_enum_members_of_any_case_are_constants_and_privates_are_not():
    color = _child(_one(SHAPES_SRC), "Color")
    assert [(c.kind, c.name, c.sig) for c in color.children] == [(Kind.CONSTANT, "RED", ""), (Kind.CONSTANT, "green", "")]
    assert dict(color.children[1].attrs) == {"value": "2"}


def test_a_type_alias_shows_its_target_and_a_plain_class_has_no_kind():
    m = _one(SHAPES_SRC)
    assert _child(m, "Number").sig == "= int | float" and _child(m, "Maybe").sig == "= int | None"
    assert "kind" not in dict(_child(m, "Plain").attrs)
