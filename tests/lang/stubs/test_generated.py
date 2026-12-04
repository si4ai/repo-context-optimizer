"""Generated stub names (rco.lang.stubs.generated): the stem a stub is named after, the names code uses."""
from rco.lang.stubs.generated import go_import, refs, stub_stem


def test_stub_stems_take_the_longest_suffix():
    assert stub_stem("gen/shop/v1/order_pb2.py") == "order"
    assert stub_stem("gen/order_pb2_grpc.pyi") == "order"
    assert stub_stem("api/rpc_grpc.pb.go") == "rpc"
    assert stub_stem("api/rpc.pb.go") == "rpc"
    assert stub_stem("web/order_grpc_web_pb.d.ts") == "order"
    assert stub_stem("cc/order.grpc.pb.h") == "order"
    assert stub_stem("lib/order_services_pb.rb") == "order"
    assert stub_stem("app/order.py") is None and stub_stem("_pb2.py") is None


def test_refs_by_language():
    assert ("stem", "order") in refs("a.py", b"from shop.v1 import order_pb2, order_pb2_grpc\n")
    assert ("stem", "order") in refs("a.ts", b"import { Order } from './gen/order_pb';\n")
    assert ("stem", "order") in refs("a.cc", b'#include "shop/v1/order.grpc.pb.h"\n')
    assert ("go", "example.com/shop/v1") in refs("a.go", b'import (\n  shopv1 "example.com/shop/v1"\n)\n')
    assert ("java", "com.ex.shop") in refs("A.kt", b"import com.ex.shop.OrderProto\n")
    assert ("cs", "Ex.Shop") in refs("A.cs", b"using Ex.Shop;\n")
    assert ("rs", "shop.v1") in refs("lib.rs", b'tonic::include_proto!("shop.v1");\n')
    assert ("rs", "shop.v1") in refs("lib.rs", b'include!(concat!(env!("OUT_DIR"), "/shop.v1.rs"));\n')
    assert refs("a.py", b"import os\n") == []


def test_go_import_drops_the_package_name():
    assert go_import("example.com/shop/v1;shopv1") == "example.com/shop/v1"
    assert go_import("example.com/shop/v1") == "example.com/shop/v1"
