"""External imports of one Python file (rco.lang.python.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_python_externals_are_the_top_level_names_no_repo_module_answers_to():
    files = {"pkg/__init__.py": "", "pkg/core.py": "",
             "pkg/app.py": ("from __future__ import annotations\nimport os, jwt.algorithms\nimport pkg.core\n"
                            "from . import core\nfrom pkg import core as c\nfrom fastapi import FastAPI\n"
                            "# import hidden\nimport sqlalchemy.orm as orm\n")}
    assert _ext(files, "pkg/app.py") == ("fastapi", "jwt", "os", "sqlalchemy")


def test_python_a_script_beside_its_helper_does_not_count_the_helper():
    files = {"scripts/run.py": "import helper\nimport redis\nimport sub.mod\n", "scripts/helper.py": "",
             "scripts/sub/__init__.py": ""}
    assert _ext(files, "scripts/run.py") == ("redis",)


def test_python_a_file_that_does_not_parse_has_none():
    assert _ext({"a.py": "import (\n"}, "a.py") == ()
