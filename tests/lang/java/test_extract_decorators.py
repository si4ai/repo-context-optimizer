"""Java decorators and annotations on nodes (card 1623)."""
from rco.lang.java.extract import JavaExtractor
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

    (container,) = JavaExtractor().extract(SourceFile("A.java", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_java_annotations_are_decorators_but_the_compiler_hints_are_not():
    text = ('package a;\n@RestController\n@RequestMapping("/api")\npublic class A {\n'
            '  @Override public String toString() { return ""; }\n'
            '  @GetMapping(value = "/x", produces = "json")\n  @Transactional public String get() { return ""; }\n'
            '  @Autowired private int f;\n  @SuppressWarnings("x") public int plain() { return 1; }\n}\n')
    assert _decorated(text) == {"A": 'RestController, RequestMapping("/api")',
                                "A.get": 'GetMapping(value = "/x", produces = "json"), Transactional'}


def test_java_a_long_annotation_is_cut():
    text = "@Doc(" + '"' + "x" * 200 + '"' + ")\npublic class A {}\n"
    got = _decorated(text)["A"]
    assert len(got) == 120 and got.endswith("...")
