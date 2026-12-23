"""Swift decorators and annotations on nodes (card 1623)."""
from rco.lang.swift.extract import SwiftExtractor
from rco.core.model import Node, SourceFile


def _decorated(text: str) -> dict[str, str]:
    """Qualified node name -> its attrs.decorators, for the nodes that have any."""
    out: dict[str, str] = {}

    def walk(nodes: tuple[Node, ...] | list[Node], above: str) -> None:
        for n in nodes:
            name = f"{above}{n.name}"
            if "decorators" in dict(n.attrs):
                out[name] = dict(n.attrs)["decorators"]
            walk(n.children, name + ".")

    (container,) = SwiftExtractor().extract(SourceFile("A.swift", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_swift_attributes_are_decorators_but_the_compiler_hints_are_not():
    text = ('@MainActor\npublic final class V {\n  @available(iOS 13, *) public func a() {}\n  @objc public func b() {}\n}\n'
            '@discardableResult public func g() -> Int { 1 }\n')
    assert _decorated(text) == {"V": "MainActor", "V.b": "objc"}
