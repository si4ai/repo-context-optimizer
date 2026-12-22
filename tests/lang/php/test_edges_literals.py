"""PHP edges from a class named by a whole string (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".php")}


LIB = {"src/Foo/Bar.php": "<?php\nnamespace App\\Foo;\nclass Bar {}\n",
       "src/Foo/Thing.php": "<?php\nnamespace App\\Foo;\nclass Thing {}\n"}


def test_a_double_quoted_and_a_single_quoted_class_name_are_edges():
    use = '<?php\n$a = new ("App\\\\Foo\\\\Bar");\n$b = [\'class\' => \'App\\Foo\\Thing\'];\n'
    assert _edges({**LIB, "src/use.php": use})["src/use.php"] == ("src/Foo/Bar.php", "src/Foo/Thing.php")


def test_a_leading_separator_and_a_doubled_single_quoted_separator_are_read():
    use = "<?php\n$a = '\\\\App\\\\Foo\\\\Bar'; $b = class_exists('\\App\\Foo\\Thing');\n"
    assert _edges({**LIB, "src/use.php": use})["src/use.php"] == ("src/Foo/Bar.php", "src/Foo/Thing.php")


def test_only_a_whole_string_that_names_an_in_repo_class_is_read():
    use = ('<?php\n$a = "App\\Foo\\$q"; $b = "App\\Foo\\{$q}"; $c = "App\\Foo\\Thing is a class";\n'
           '$d = "App\\Foo\\Missing"; $e = \'Bar\'; $f = "App\\tFoo\\Bar"; $g = "Other\\Foo\\Bar";\n'
           "// 'App\\Foo\\Bar'\n$h = 'App\\Foo\\' . $n;\n")
    assert _edges({**LIB, "src/use.php": use})["src/use.php"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "src/use.php": "<?php\n$a = 'App\\Foo\\Bar';\n"}
    assert _edges(files) == _edges(files)
