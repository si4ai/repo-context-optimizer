"""Protocol Buffers: `.proto` files (extract.py, edges.py, env.py). The LANGUAGE spec is in rco.registry.

Trees: the file's `syntax` or `edition` and `package` are attrs of its
SRCMODULE; each `import` is a FIELD (kind import, public or weak), each
file `option` a CONSTANT (kind option). A `message` is a CLASS (kind
message) whose FIELD children are its fields, `oneof` members and `map`
fields, with the label, type and number as sig (`repeated string = 3`). An
`enum` is a CLASS (kind enum) with a CONSTANT per value; a `service` is a
CLASS (kind service) with a METHOD per `rpc` whose sig is its request and
response (`(GetReq) returns (stream Item)`); an `extend` block is a CLASS
(kind extend). Nested messages and enums are top-level CLASS nodes named
by their dotted path (`Outer.Inner`). A file the parser cannot read still
shows by path.

Edges: `import "a/b.proto"` (also `public` and `weak`) resolves to the repo
.proto whose path is the import path or ends with `/` plus it; when several
do, the ones under the importer's own include root win (the directory the
importer's path shares with theirs), else every one. `google/protobuf/*` and
other imports not in the repo add no edge.

Generated code (protoc stubs, rco.lang.stubs) reads a .proto at build
time; its link to the code that imports the stubs is in rco.lang.stubs.
A change to a .proto that no code of another language reaches selects
every test (rco.registry `contract`, rco.ci.affected).

Environment: `probe:proto` (env.py) keys a pass record on the `protoc` and
`buf` versions and the well-known types next to `protoc`; a missing tool
is its own value. `PROTOC` and `PROTOC_INCLUDE` (read by prost-build and
other build scripts) are env components.
"""
