"""Stub edges (rco.lang.stubs.edges): stub to contract, generated names to contract, .pyi beside .py."""
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture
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


def test_java_generated_grpc_stub_links_its_proto_without_package_options():
    files = {
        "proto/shop.proto": 'syntax = "proto3";\npackage shop;\nmessage Order { string id = 1; }\nservice Shop {}\n',
        "gen/ShopGrpc.java": "package gen;\npublic final class ShopGrpc {}\n",
        "gen/ShopOuterClass.java": "package gen;\npublic final class ShopOuterClass {}\n",
    }
    assert _edges(files, "gen/ShopGrpc.java") == ("proto/shop.proto",)
    assert _edges(files, "gen/ShopOuterClass.java") == ("proto/shop.proto",)


def test_proto_change_reaches_tests_through_java_generated_stubs(tmp_path: Path):
    files = {
        "proto/shop.proto": 'syntax = "proto3";\npackage shop;\nmessage Order { string id = 1; }\nservice Shop {}\n',
        "gen/ShopGrpc.java": "package gen;\npublic final class ShopGrpc {}\n",
        "src/Client.java": "package gen;\nimport gen.ShopGrpc;\npublic class Client {}\n",
        "tests/ClientTest.java": "import gen.Client;\nclass ClientTest {}\n",
        "gen/shop_pb2.py": "class Order: pass\n",
        "tests/test_py.py": "from gen import shop_pb2\ndef test_order():\n    assert shop_pb2.Order\n",
    }
    repo, base = fixture.make_repo(tmp_path / "protojava", files)
    head = fixture.commit(repo, {"proto/shop.proto": files["proto/shop.proto"].replace("string id = 1", "string id = 1; string note = 2")})
    got = affected(repo, base, head)
    assert not got.run_all, got.reasons
    assert "tests/test_py.py" in got.tests
    assert "gen/ShopGrpc.java" in got.files
    assert "src/Client.java" in got.files


def test_graphql_generated_client_links_schema_without_codegen_config():
    files = {
        "schema.graphql": "type Order { id: ID! }\n",
        "gen/api.generated.ts": "export type Order = { id: string };\n",
        "gen/schema.generated.ts": "export type Order = { id: string };\n",
    }
    assert "schema.graphql" in _edges(files, "gen/api.generated.ts")
    assert "schema.graphql" in _edges(files, "gen/schema.generated.ts")


def test_graphql_change_reaches_tests_through_generated_client(tmp_path: Path):
    files = {
        "schema.graphql": "type Order { id: ID! }\ntype Query { order(id: ID!): Order }\n",
        "gen/api.generated.ts": "export type Order = { id: string };\n",
        "tests/api.test.ts": "import { Order } from '../gen/api.generated';\ntest('api', () => { Order; });\n",
    }
    repo, base = fixture.make_repo(tmp_path / "gqlgen", files)
    head = fixture.commit(repo, {"schema.graphql": files["schema.graphql"].replace("id: ID! }", "id: ID! name: String }")})
    got = affected(repo, base, head)
    assert not got.run_all, got.reasons
    assert "tests/api.test.ts" in got.tests
