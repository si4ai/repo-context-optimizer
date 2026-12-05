"""Python stub file Trees (rco.lang.stubs.pyi): a SRCMODULE with the Python members."""
from rco.core.model import Kind, SourceFile
from rco.lang.pyi.extract import PyiExtractor


def test_a_stub_is_a_srcmodule_with_its_members():
    ex = PyiExtractor()
    assert ex.claims("pkg/money.pyi") and not ex.claims("pkg/money.py")
    [mod] = ex.extract(SourceFile("pkg/money.pyi", "0", b'"""Money."""\nclass Cents:\n    n: int\n'
                                                       b"def add(a: int, b: int) -> int: ...\n"))
    assert mod.kind is Kind.SRCMODULE and mod.name == "pkg/money.pyi" and dict(mod.attrs) == {"lang": "pyi"}
    assert {(c.kind, c.name) for c in mod.children} >= {(Kind.CLASS, "Cents"), (Kind.FUNCTION, "add")}


def test_a_stub_that_does_not_parse_shows_by_path():
    [node] = PyiExtractor().extract(SourceFile("pkg/bad.pyi", "0", b"def (:\n"))
    assert node.kind is Kind.FILE and node.path == "pkg/bad.pyi"


def test_a_stub_names_its_class_shapes_and_aliases():
    src = (b"from enum import Enum\nfrom typing import Protocol, TypeAlias\n"
           b"class C(Enum):\n    A = 1\nclass P(Protocol): ...\nN: TypeAlias = int\n")
    [mod] = PyiExtractor().extract(SourceFile("pkg/s.pyi", "0", src))
    assert {c.name: dict(c.attrs).get("kind") for c in mod.children} == {"C": "enum", "P": "protocol", "N": "alias"}
