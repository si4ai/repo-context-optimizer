"""Go: a go.work use line and a replace line decide which directory a module path means."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".go")}, facts


def test_a_go_work_use_picks_the_copy_of_a_module_it_names():
    g, facts = _edges({
        "go.work": "go 1.22\nuse (\n\t./real\n)\n",
        "real/go.mod": "module example.com/lib\n", "real/lib.go": "package lib\n",
        "vendored/shallow/go.mod": "module example.com/lib\n", "vendored/shallow/lib.go": "package lib\n",
        "a/go.mod": "module example.com/a\n",
        "a/main.go": "package main\nimport \"example.com/lib\"\n",
    })
    assert g["a/main.go"] == ("real/lib.go",)
    assert facts.go_modules[0] == ("example.com/lib", "real")


def test_without_a_go_work_the_shallower_copy_still_wins():
    g, _ = _edges({
        "real/deep/go.mod": "module example.com/lib\n", "real/deep/lib.go": "package lib\n",
        "x/go.mod": "module example.com/lib\n", "x/lib.go": "package lib\n",
        "a/go.mod": "module example.com/a\n",
        "a/main.go": "package main\nimport \"example.com/lib\"\n",
    })
    assert g["a/main.go"] == ("x/lib.go",)


def test_a_replace_to_a_local_directory_binds_the_module_path():
    g, _ = _edges({
        "a/go.mod": "module example.com/a\nrequire github.com/old/lib v1.0.0\n"
                    "replace github.com/old/lib => ../fork\n",
        "a/main.go": "package main\nimport \"github.com/old/lib/sub\"\n",
        "fork/go.mod": "module github.com/new/lib\n", "fork/sub/s.go": "package sub\n",
    })
    assert g["a/main.go"] == ("fork/sub/s.go",)


def test_a_replace_block_a_versioned_left_side_and_a_comment_are_read():
    g, _ = _edges({
        "a/go.mod": "module example.com/a\nreplace (\n\t// pin\n\tgithub.com/x/y v1.2.3 => ./third_party/y\n"
                    "\tgithub.com/p/q => github.com/p/q v2.0.0\n)\n",
        "a/main.go": "package main\nimport \"github.com/x/y\"\nimport \"github.com/p/q\"\n",
        "a/third_party/y/go.mod": "module github.com/x/y\n", "a/third_party/y/y.go": "package y\n",
    })
    assert g["a/main.go"] == ("a/third_party/y/y.go",)


def test_a_replace_to_a_directory_with_no_go_mod_or_outside_the_repo_is_ignored():
    _, facts = _edges({
        "a/go.mod": "module example.com/a\nreplace x/y => ./nomod\nreplace x/z => ../../out\n",
        "a/nomod/f.go": "package f\n",
    })
    assert facts.go_modules == (("example.com/a", "a"),)
