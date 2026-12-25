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


def test_go_edge_targets_all_non_test_files_of_the_package_dir():
    # importing a Go package links every non-test .go file in that package
    # directory in path order, never a _test.go file or a subdirectory's file.
    files = {"go.mod": "module example.com/app\n",
             "main.go": "package main\nimport \"example.com/app/svc\"\n",
             "svc/b.go": "package svc\n", "svc/a_test.go": "package svc\n",
             "svc/a.go": "package svc\n", "svc/0/z.go": "package z\n", "svc/z.go": "package svc\n"}
    assert _edges(files, "main.go") == ("svc/a.go", "svc/b.go", "svc/z.go")
    del files["svc/a.go"]
    assert _edges(files, "main.go") == ("svc/b.go", "svc/z.go")


def test_go_same_package_edges_link_peer_non_test_files():
    files = {"go.mod": "module example.com/app\n",
             "svc/user.go": "package svc\n",
             "svc/helper.go": "package svc\n",
             "svc/user_test.go": "package svc\n"}
    assert _edges(files, "svc/user_test.go") == ("svc/helper.go", "svc/user.go")
    assert _edges(files, "svc/user.go") == ("svc/helper.go",)
