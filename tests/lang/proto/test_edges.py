"""Protocol Buffers edges (rco.lang.proto.edges): imports resolved under each include root."""
from rco.core.edges import file_edges, repo_facts
from rco.lang.proto.edges import imports, options


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_imports_resolve_by_path_suffix_and_skip_the_well_known_types():
    files = {"protos/shop/v1/common.proto": "syntax = 'proto3';\n",
             "protos/shop/v1/order.proto": ('syntax = "proto3";\nimport "shop/v1/common.proto";\n'
                                            'import public "google/protobuf/any.proto";\n'
                                            '// import "shop/v1/gone.proto";\nimport weak "shop/v1/user.proto";\n'),
             "protos/shop/v1/user.proto": ""}
    assert _edges(files, "protos/shop/v1/order.proto") == ("protos/shop/v1/common.proto",
                                                           "protos/shop/v1/user.proto")


def test_the_importers_own_root_wins_over_another_copy():
    files = {"a/protos/x/c.proto": "", "b/protos/x/c.proto": "",
             "a/protos/x/m.proto": 'import "x/c.proto";\n', "z/m.proto": 'import "x/c.proto";\n'}
    assert _edges(files, "a/protos/x/m.proto") == ("a/protos/x/c.proto",)
    # no root of its own: every copy, since protoc's -I picks one rco cannot see
    assert _edges(files, "z/m.proto") == ("a/protos/x/c.proto", "b/protos/x/c.proto")


def test_imports_and_options_read_only_code():
    text = ('package a.b; // package wrong;\noption go_package = "ex.com/a/b;ab";\n'
            'option java_package = "com.ex.ab";\noption csharp_namespace = "Ex.AB";\nimport "c.proto";\n')
    assert imports(text) == ["c.proto"]
    assert options(text) == {"package": "a.b", "go_package": "ex.com/a/b;ab", "java_package": "com.ex.ab",
                             "csharp_namespace": "Ex.AB"}
