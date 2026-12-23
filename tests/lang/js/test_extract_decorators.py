"""JS and TS decorators and annotations on nodes (card 1623)."""
from rco.lang.js.extract import JsExtractor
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

    (container,) = JsExtractor().extract(SourceFile("a.ts", "sha", text.encode()))
    walk(container.children, "")
    return out


def test_ts_decorators_on_a_class_and_its_methods():
    text = ("@Component({\n  selector: 'x',\n})\nexport class A {\n  @Input() name: string;\n  @HostListener('click')\n"
            "  onClick() {}\n  @Get('/a') @Auth()\n  list(): number { return 1 }\n  plain() {}\n}\n"
            "@Injectable() export class B { }\nexport function plain() {}\n")
    assert _decorated(text) == {"A": "Component({ selector: 'x', })", "A.onClick": "HostListener('click')",
                                "A.list": "Get('/a'), Auth()", "B": "Injectable()"}


def test_ts_a_decorator_with_no_declaration_after_it_is_dropped():
    assert _decorated("export class A {\n  @Orphan()\n}\n") == {}
