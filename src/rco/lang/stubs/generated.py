"""generated stub names.

recall-biased: stub linking prefers catching every test that depends on a changed
schema over missing a broken contract test. A generated Java name that matches a
.proto stem without case links that proto, even when the package options are absent.
"""
from __future__ import annotations

import re

from rco.core import textio

# generated file suffix (after the .proto stem) -> the generator; longest first
PROTO_SUFFIXES: tuple[str, ...] = tuple(sorted((
    "_pb2.py", "_pb2_grpc.py", "_pb2.pyi", "_pb2_grpc.pyi",  # protoc --python_out, grpcio-tools, mypy-protobuf
    ".pb.go", "_grpc.pb.go", ".pb.gw.go", ".pb.validate.go", "_vtproto.pb.go",  # protoc-gen-go and friends
    "_pb.js", "_pb.d.ts", "_grpc_pb.js", "_grpc_pb.d.ts", "_grpc_web_pb.js", "_grpc_web_pb.d.ts",
    "_pb.ts", "_connect.ts", "_connect.js",  # protoc-gen-js, grpc-web, protobuf-es, connect-es
    ".pb.h", ".pb.cc", ".grpc.pb.h", ".grpc.pb.cc",  # protoc --cpp_out, grpc_cpp_plugin
    "_pb.rb", "_services_pb.rb",  # protoc --ruby_out, grpc_tools_ruby_protoc
    ".pb.swift", ".grpc.swift", ".pb.dart", ".pbgrpc.dart", ".pbenum.dart", ".pbjson.dart",
), key=lambda s: (-len(s), s)))

# names a file uses for a stub; group 1 is the .proto stem
_STEM_REFS = (
    re.compile(rb"\b(\w+?)_pb2(?:_grpc)?\b"),  # Python
    re.compile(rb"\b(\w+?)_(?:grpc_web_|grpc_)?pb\b"),  # JS, TS, Ruby
    re.compile(rb"\b(\w+?)_connect\b"),  # connect-es
    re.compile(rb"([\w-]+?)(?:\.grpc)?\.pb\.h\b"),  # C, C++
)
_GO_STRING = re.compile(rb'"([\w.\-~/]+)"')
_JVM_IMPORT = re.compile(rb"\bimport\s+(?:static\s+)?([\w.]+)")
_CS_USING = re.compile(rb"\busing\s+(?:static\s+)?([\w.]+)\s*;")
_RS_PACKAGE = re.compile(rb'include_proto!\s*\(\s*"([\w.]+)"|"/([\w.]+)\.rs"')


def stub_stem(path: str) -> str | None:
    """The .proto stem a generated file is named after, or None."""
    name = path.rsplit("/", 1)[-1]
    for s in PROTO_SUFFIXES:
        if name.endswith(s) and len(name) > len(s):
            return name[: -len(s)]
    # grpc-java and protoc java_outer_classname outputs: ShopGrpc.java, ShopOuterClass.java.
    # The stem is matched without case, because Java writes it in CamelCase.
    for s in ("Grpc.java", "OuterClass.java"):
        if name.endswith(s) and len(name) > len(s):
            return name[: -len(s)]
    return None


def go_import(go_package: str) -> str:
    """The import path of a `go_package` option (`example.com/x/v1;xv1` -> `example.com/x/v1`)."""
    return go_package.split(";", 1)[0].strip()


def refs(path: str, data: bytes) -> list[tuple[str, str]]:
    """(kind, key) pairs: the generated names a code file uses, by the kind of name."""
    out: list[tuple[str, str]] = []
    if b"_pb" in data or b".pb." in data or b"_connect" in data:
        for rx in _STEM_REFS:
            out += [("stem", textio.decode_outside(m)) for m in rx.findall(data)]
    ext = path.rsplit(".", 1)[-1]
    if ext == "go":
        out += [("go", textio.decode_outside(m)) for m in _GO_STRING.findall(data)]
    elif ext in ("java", "kt", "kts", "scala"):
        for m in _JVM_IMPORT.findall(data):
            parts = textio.decode_outside(m).split(".")
            out += [("java", ".".join(parts[:k])) for k in range(1, len(parts))]
    elif ext == "cs":
        out += [("cs", textio.decode_outside(m)) for m in _CS_USING.findall(data)]
    elif ext == "rs":
        out += [("rs", textio.decode_outside(a or b)) for a, b in _RS_PACKAGE.findall(data)]
    return out
