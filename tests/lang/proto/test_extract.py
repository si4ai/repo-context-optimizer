"""Protocol Buffers Trees (rco.lang.proto.extract): package, imports, options, messages, enums, services."""
from rco.core.model import Kind, SourceFile
from rco.lang.proto.extract import ProtoExtractor, parse

TEXT = '''// Greeter service
syntax = "proto3";
package demo.v1;
import "google/protobuf/timestamp.proto";
import public "demo/v1/common.proto";
option go_package = "example.com/demo/v1;demov1";
/* a block comment: message Hidden { int32 x = 1; } */
message Hello {
  string name = 1 [json_name = "n"];
  repeated int32 ids = 2;
  map<string, Item> items = 3;
  oneof kind { int64 num = 4; string txt = 5; }
  message Item { optional bool ok = 1; }
  enum Mode { MODE_UNSPECIFIED = 0; MODE_A = 1 [deprecated = true]; }
  reserved 9, 10;
}
service Greeter {
  rpc Say (Hello) returns (stream Hello);
  rpc Ping(Hello) returns (Hello) { option idempotency_level = NO_SIDE_EFFECTS; }
}
extend google.protobuf.FieldOptions { string tag = 50000; }
'''


def _flat(nodes):
    return {n.name: n for n in nodes}


def test_messages_enums_services_and_extends():
    nodes, attrs = parse(TEXT)
    assert attrs == {"syntax": "proto3", "package": "demo.v1"}
    by = _flat(nodes)
    assert [n.name for n in nodes if n.kind is Kind.CLASS] == [
        "Hello", "Hello.Item", "Hello.Mode", "Greeter", "extend google.protobuf.FieldOptions"]
    hello = {c.name: (c.sig, dict(c.attrs)) for c in by["Hello"].children}
    assert hello == {"name": ("string = 1", {"number": "1"}), "ids": ("repeated int32 = 2", {"number": "2"}),
                     "items": ("map<string, Item> = 3", {"number": "3"}),
                     "num": ("int64 = 4", {"number": "4", "oneof": "kind"}),
                     "txt": ("string = 5", {"number": "5", "oneof": "kind"})}
    assert [(c.name, c.attrs) for c in by["Hello.Mode"].children] == [
        ("MODE_UNSPECIFIED", (("value", "0"),)), ("MODE_A", (("value", "1"),))]
    assert [(c.kind, c.name, c.sig) for c in by["Greeter"].children] == [
        (Kind.METHOD, "Say", "(Hello) returns (stream Hello)"), (Kind.METHOD, "Ping", "(Hello) returns (Hello)")]
    assert dict(by["Greeter"].attrs) == {"kind": "service"}
    assert "Hidden" not in by  # a comment is not code


def test_imports_and_options_are_nodes():
    by = _flat(parse(TEXT)[0])
    assert dict(by["import google/protobuf/timestamp.proto"].attrs) == {"kind": "import"}
    assert dict(by["import demo/v1/common.proto"].attrs) == {"kind": "public"}
    assert dict(by["go_package"].attrs) == {"kind": "option", "value": '"example.com/demo/v1;demov1"'}


def test_extractor_wraps_the_file_and_survives_garbage():
    ex = ProtoExtractor()
    assert ex.claims("a/b.proto") and not ex.claims("a/b.py")
    [mod] = ex.extract(SourceFile("demo/v1/hello.proto", "0", TEXT.encode()))
    assert mod.kind is Kind.SRCMODULE and dict(mod.attrs) == {"lang": "proto", "package": "demo.v1",
                                                              "syntax": "proto3"}
    assert mod.doc == "Greeter service"
    [bad] = ex.extract(SourceFile("x.proto", "0", b"message { } } = ; rpc ( \"open"))
    assert bad.kind is Kind.SRCMODULE and bad.path == "x.proto"


def test_proto2_groups_and_editions():
    nodes, attrs = parse('edition = "2023";\npackage p;\nmessage M {\n  optional group G = 1 { optional int32 a = 2; }\n'
                         '  required string s = 3;\n  extensions 100 to max;\n}\n')
    assert attrs == {"edition": "2023", "package": "p"}
    [m] = nodes
    assert [(c.name, c.sig) for c in m.children] == [("G", "optional group = 1"), ("s", "required string = 3")]


DOCS = '''\
// A point.
// two lines of doc.
message Point {
  // The x position.
  int32 x = 1; // trailing remark, not the doc of y
  int32 y = 2;
  /* The block doc. */
  int32 z = 3;
  oneof kind {
    // Number choice.
    int64 num = 4;
  }
}
/** The colors. */
enum Color {
  // No color.
  NONE = 0;
  RED = 1;
}

// The store.
service Store {
  // Get one.
  rpc Get (Point) returns (Point);
  rpc Put (Point) returns (Point);
}
'''


def test_leading_comments_are_the_doc_of_messages_fields_enums_and_rpcs():
    (mod,) = ProtoExtractor().extract(SourceFile("a.proto", "0", DOCS.encode()))
    point, color, store = mod.children
    assert point.doc == "A point."
    assert [(f.name, f.doc) for f in point.children] == [
        ("x", "The x position."), ("y", ""), ("z", "The block doc."), ("num", "Number choice.")]
    assert color.doc == "The colors." and [(c.name, c.doc) for c in color.children] == [("NONE", "No color."), ("RED", "")]
    assert store.doc == "The store." and [(m.name, m.doc) for m in store.children] == [("Get", "Get one."), ("Put", "")]
