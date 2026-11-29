"""Go import edges (rco.lang.go.edges)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_go_same_module_path_prefers_shallower_manifest():
    # card 1350: two go.mod files with the same module path (cli/cli has a
    # copy under .github); imports should resolve to the shallower tree
    files = {"go.mod": "module example.com/app\n",
             "cmd/app/main.go": "package main\nimport \"example.com/app/util\"\n",
             "util/u.go": "package util\n",
             ".testdata/go.mod": "module example.com/app\n",
             ".testdata/util/u.go": "package util\n"}
    assert _edges(files, "cmd/app/main.go") == ("util/u.go",)


def test_go_edges():
    files = {"go.mod": "module example.com/app\n\ngo 1.22\n",
             "cmd/app/main.go": ('package main\nimport (\n\t"fmt"\n\tsvc "example.com/app/svc"\n'
                                 '\t// "example.com/app/dead"\n)\nimport "example.com/app/util"\n'),
             "svc/a.go": "package svc\n", "svc/a_test.go": "package svc\n",
             "util/u.go": "package util\n", "dead/d.go": "package dead\n"}
    assert _edges(files, "cmd/app/main.go") == ("svc/a.go", "util/u.go")
