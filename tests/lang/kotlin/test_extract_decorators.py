"""Kotlin decorators and annotations on nodes (card 1623)."""
from rco.lang.kotlin.extract import KotlinExtractor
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

    (container,) = KotlinExtractor().extract(SourceFile("A.kt", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_kotlin_annotations_are_decorators_but_suppress_is_not():
    text = ('package a\n@Composable\nfun Hello() {}\n@Suppress("x") @get:JvmName("z") class K {\n'
            '  @Test fun t() {}\n  @Suppress("y") fun quiet() {}\n}\n')
    assert _decorated(text) == {"Hello": "Composable", "K": 'JvmName("z")', "K.t": "Test"}
