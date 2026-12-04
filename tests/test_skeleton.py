"""Step-1 skeleton: the package imports, the registry is sorted, the CLI dispatches."""
from pathlib import Path

from rco import cli, extract
from rco.core import canon
from rco.core.model import Kind, Map, Node, Tree, walk
from rco.core.output import Exit


def test_registry_sorted_and_complete():
    names = [e.name for e in extract.EXTRACTORS]
    assert names == sorted(names) == ["c", "cli", "cobol", "csharp", "css", "docker", "go", "gocli", "graphql", "java", "javacli", "javahttp", "js", "kotlin", "kotlincli", "kotlinhttp", "php", "proto", "pyi", "python",
                                      "routes", "ruby", "rust", "rustcli", "sfc", "shell", "sql", "swift", "terraform"]
    vers = extract.versions()
    assert vers == tuple(sorted(vers))
    assert "redact" in dict(vers)


def test_canonical_roundtrip():
    t = Tree("pkg", "sha256:" + "0" * 64, (("python", "1"),),
             (Node(Kind.PYMODULE, "pkg.core", "pkg/core.py",
                   children=(Node(Kind.FUNCTION, "run", "", "() -> int"),)),))
    m = Map("a" * 40, (t,))
    obj = canon.map_to_obj(m)
    assert canon.map_from_obj(obj) == m
    assert [k for k, _ in walk(t)] == ["pymodule:pkg/core.py:pkg.core", "function:pkg/core.py:run"]


def test_cli_usage_exit_2(capsys):
    assert cli.main(["nope"]) == Exit.USAGE
    assert cli.main(["check"]) == Exit.USAGE

def test_commands_doc_names_landed_diff_and_output_contract():
    """The commands doc must not call rco diff or the output contract unimplemented."""
    text = (Path(__file__).resolve().parents[1] / "docs" / "commands.md").read_text(encoding="utf-8")
    assert "Nothing below is implemented yet" not in text
    shipped = text.split("# Commands", 1)[1].split("\n## ", 1)[0]
    assert "output contract" in shipped.lower()
    for name in ("map", "tree", "forest", "diff", "tests", "merge-check", "baseline", "verify", "init"):
        assert f"`rco {name}`" in shipped, name
    assert "not implemented yet" not in shipped


def test_a_module_has_only_one_leading_docstring():
    """A second module or function docstring is a dead string, as in the scan.scan merge (D3)."""
    import ast
    from pathlib import Path

    def leading(body: list) -> int:
        n = 0
        for stmt in body:
            val = getattr(stmt, "value", None)
            if isinstance(stmt, ast.Expr) and isinstance(val, ast.Constant) and isinstance(val.value, str):
                n += 1
            else:
                break
        return n

    root = Path(__file__).resolve().parents[1] / "src"
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text())
        nodes = [tree, * (n for n in ast.walk(tree)
                          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))]
        for node in nodes:
            assert leading(node.body) <= 1, (path, getattr(node, "name", "<module>"))
