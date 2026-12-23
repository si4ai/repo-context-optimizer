"""PHP decorators and annotations on nodes (card 1623)."""
from rco.lang.php.extract import PhpExtractor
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

    (container,) = PhpExtractor().extract(SourceFile("A.php", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_php_attributes_are_decorators():
    text = ("<?php\nnamespace A;\n#[Route('/x', name: 'y')]\nfinal class C {\n  #[Get('/a')]\n  public function a(): void {}\n}\n"
            "#[Pure]\nfunction f() {}\n")
    assert _decorated(text) == {"C": "Route('/x', name: 'y')", "C.a": "Get('/a')", "f": "Pure"}
