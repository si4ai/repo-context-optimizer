"""C# decorators and annotations on nodes (card 1623)."""
from rco.lang.csharp.extract import CSharpExtractor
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

    (container,) = CSharpExtractor().extract(SourceFile("A.cs", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_csharp_attributes_are_decorators():
    text = ('namespace N;\n[ApiController, Route("api/[controller]")]\npublic class C {\n  [HttpGet("x")]\n  [Authorize]\n'
            '  public string Get() => "";\n  [return: NotNull] public int M() => 1;\n}\n')
    assert _decorated(text) == {"C": 'ApiController, Route("api/[controller]")', "C.Get": 'HttpGet("x"), Authorize'}


def test_csharp_an_assembly_attribute_belongs_to_no_node():
    text = '[assembly: InternalsVisibleTo("T")]\nnamespace N;\npublic class C {}\n'
    assert _decorated(text) == {}
