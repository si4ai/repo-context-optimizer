"""Stub edges (rco.lang.stubs.edges): stub to contract, generated names to contract, .pyi beside .py."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


PROTO = {"protos/shop/v1/order.proto": ('syntax = "proto3";\npackage shop.v1;\n'
                                        'option go_package = "example.com/shop/v1;shopv1";\n'
                                        'option java_package = "com.ex.shop";\n'
                                        'option csharp_namespace = "Ex.Shop";\nmessage Order {}\n'),
         "other/order.proto": "package other;\n"}


def test_a_committed_stub_links_the_proto_whose_directories_match():
    files = dict(PROTO, **{"src/shop/v1/order_pb2.py": "", "src/shop/v1/order_pb2.pyi": "",
                           "api/order.pb.go": "package api\n"})
    assert _edges(files, "src/shop/v1/order_pb2.py") == ("protos/shop/v1/order.proto",)
    assert "protos/shop/v1/order.proto" in _edges(files, "src/shop/v1/order_pb2.pyi")
    # nothing in its directories says which: both
    assert _edges(files, "api/order.pb.go") == ("other/order.proto", "protos/shop/v1/order.proto")


def test_code_that_names_a_stub_the_tree_does_not_hold_links_the_proto():
    files = dict(PROTO, **{
        "app/use.py": "from shop.v1 import order_pb2\n",
        "app/use.go": 'package app\nimport shopv1 "example.com/shop/v1"\n',
        "app/Use.java": "package app;\nimport com.ex.shop.Order;\n",
        "app/Use.cs": "using Ex.Shop;\n",
        "app/plain.py": "import os\n"})
    assert _edges(files, "app/use.py") == ("other/order.proto", "protos/shop/v1/order.proto")
    for p in ("app/use.go", "app/Use.java", "app/Use.cs"):
        assert _edges(files, p) == ("protos/shop/v1/order.proto",), p
    assert _edges(files, "app/plain.py") == ()


def test_a_python_import_links_the_stub_file_beside_it_and_a_stub_only_module():
    files = {"pkg/__init__.py": "", "pkg/money.py": "", "pkg/money.pyi": "def add(a: int) -> int: ...\n",
             "pkg/_speed.pyi": "def fast() -> None: ...\n",
             "tests/test_money.py": "from pkg import money\nfrom pkg import _speed\n"}
    assert _edges(files, "tests/test_money.py") == ("pkg/__init__.py", "pkg/_speed.pyi", "pkg/money.py",
                                                    "pkg/money.pyi")


def test_a_type_checker_test_links_every_stub_file():
    files = {"pkg/money.py": "", "pkg/money.pyi": "", "pkg/_speed.pyi": "",
             "tests/test_types.py": "from mypy import api\n", "tests/test_cli.py": 'run(["pyright", "pkg"])\n',
             "tests/test_other.py": "# mypy is not run here\n"}
    assert _edges(files, "tests/test_types.py") == ("pkg/_speed.pyi", "pkg/money.pyi")
    assert _edges(files, "tests/test_cli.py") == ("pkg/_speed.pyi", "pkg/money.pyi")
    assert _edges(files, "tests/test_other.py") == ()


def test_a_graphql_codegen_output_links_its_schema_and_operations():
    files = {"web/codegen.yml": ("schema: schema.graphql\ndocuments: 'src/**/*.graphql'\n"
                                 "generates:\n  src/gql/graphql.ts:\n    plugins: [typescript]\n"),
             "web/schema.graphql": "type Query { me: User }\n", "web/src/q/me.graphql": "query Me { me { id } }\n",
             "web/src/gql/graphql.ts": "export type Query = {};\n",
             "web/src/app.ts": "import { Query } from './gql/graphql';\n"}
    assert _edges(files, "web/src/gql/graphql.ts") == ("web/schema.graphql", "web/src/q/me.graphql")
