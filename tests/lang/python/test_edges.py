"""Python import edges: dotted and relative imports resolve to in-repo files only."""
from rco.core.edges import file_edges, repo_facts
from rco.lang.python.edges import file_imports, index

IDX = {"app": "src/app/__init__.py", "app.util": "src/app/util/__init__.py",
       "app.util.helpers": "src/app/util/helpers.py", "app.core.engine": "src/app/core/engine.py",
       "app.core": "src/app/core/__init__.py"}


def _imp(src: str, path: str = "src/app/core/engine.py"):
    return file_imports(path, src.encode(), IDX)


def test_absolute_and_from():
    assert _imp("import app.util.helpers as h\n") == ("src/app/util/helpers.py",)
    assert _imp("from app.util import helpers\n") == ("src/app/util/helpers.py",)
    assert _imp("from app.util.helpers import clamp\n") == ("src/app/util/helpers.py",)
    assert _imp("import app.util.missing\n") == ("src/app/util/__init__.py",)


def test_relative():
    assert _imp("from ..util import helpers\n") == ("src/app/util/helpers.py",)
    assert _imp("from . import engine\n") == ()  # itself
    assert _imp("from .. import util\n") == ("src/app/util/__init__.py",)
    assert _imp("from ...... import x\n") == ()  # beyond the top
    assert _imp("from ..util import *\n") == ("src/app/util/__init__.py",)


def test_relative_from_package_init():
    assert file_imports("src/app/util/__init__.py", b"from .helpers import clamp\n",
                        IDX) == ("src/app/util/helpers.py",)


def test_external_and_broken_ignored():
    assert _imp("import os, json\nfrom collections import abc\n") == ()
    assert _imp("def broken(:\n") == ()


def test_the_language_reads_edges_through_the_index():
    src = {"pkg/__init__.py": b"", "pkg/a.py": b"from . import b\n", "pkg/b.py": b"import pkg\n",
           "tools/run.py": b"import helper\n", "tools/helper.py": b""}
    f = repo_facts(frozenset(src), src)
    assert f.py_index == index(frozenset(src), src)["py_index"]
    assert file_edges("pkg/a.py", src["pkg/a.py"], f) == ("pkg/b.py",)
    assert file_edges("pkg/b.py", src["pkg/b.py"], f) == ("pkg/__init__.py",)
    assert file_edges("tools/run.py", src["tools/run.py"], f) == ()
    assert file_edges("tools/run.py", src["tools/run.py"], f, local=True) == ("tools/helper.py",)


def test_a_string_literal_import_call_is_an_edge():
    assert _imp('import importlib\nm = importlib.import_module("app.util.helpers")\n') == (
        "src/app/util/helpers.py",)
    assert _imp('from importlib import import_module\nimport_module("app.util.missing")\n') == (
        "src/app/util/__init__.py",)
    assert _imp('m = __import__("app.util.helpers")\n') == ("src/app/util/helpers.py",)


def test_a_string_that_is_a_module_name_or_module_and_attribute_is_an_edge():
    assert _imp('PLUGINS = ["app.util.helpers"]\n') == ("src/app/util/helpers.py",)
    assert _imp('ENTRY = "app.util.helpers:clamp"\n') == ("src/app/util/helpers.py",)
    assert _imp('ENTRY = "app.util.helpers:Box.run"\n') == ("src/app/util/helpers.py",)


def test_only_literal_strings_are_read():
    assert _imp('import importlib\nn = "helpers"\nimportlib.import_module(f"app.util.{n}")\n') == ()
    assert _imp('import importlib\nimportlib.import_module("app.util." + "helpers")\n') == ()
    assert _imp('import importlib\nimportlib.import_module(".helpers", pkg)\n') == ()
    assert _imp('getattr(mod, "app.util.helpers.clamp")\nx = "app.util.helpers.clamp"\n') == ()
    assert _imp('x = "see app.util.helpers"\ny = "app.util.helpers and more"\nz = "os.path"\n') == ()
    assert _imp('x = "helpers"\ny = "app"\n') == ()  # no dot and no colon: an ordinary word


def test_a_dotted_name_outside_a_module_level_table_is_not_an_edge():
    assert _imp('def f():\n    return "app.util.helpers"\n') == ()
    assert _imp('cache(code=("app.util.helpers",))\n') == ()
    assert _imp('class K:\n    names = ("app.util.helpers",)\n') == ()
    assert _imp('def f():\n    return "app.util.helpers:clamp"\n') == ("src/app/util/helpers.py",)
