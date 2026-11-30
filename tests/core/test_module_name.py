"""Path-to-dotted module names and the optional `module: name` header (card 1392)."""
from rco.core.module_name import file_module, header_module, leading_comment, module_name, stamp_module
from rco.core.model import Kind, Node


def test_module_name_strips_src_and_init():
    assert module_name("src/rco/lang/python/__init__.py") == "rco.lang.python"
    assert module_name("tools/x.py") == "tools.x"
    assert module_name("setup.py") == "setup"
    assert module_name("web/api.ts") == "web.api"
    assert module_name("src/__init__.py") == "."


def test_header_module_reads_first_comment_line_only():
    assert header_module("module: custom.name") == "custom.name"
    assert header_module("module:  custom.name  ") == "custom.name"
    assert header_module("Module: custom.name") is None
    assert header_module("a module: custom.name") is None
    assert header_module("module:") is None
    assert header_module("") is None


def test_leading_comment_skips_shebang_and_stops_at_code():
    assert leading_comment("# module: a.b\ncode()\n") == "module: a.b"
    assert leading_comment("#!/usr/bin/env python3\n# module: a.b\n") == "module: a.b"
    assert leading_comment('"""doc"""\n# module: a.b\n') == ""
    assert leading_comment("def f():\n    # module: a.b\n    pass\n") == ""
    assert leading_comment("/* module: js.mod */\nexport const x = 1;\n") == "module: js.mod"
    assert leading_comment("-- module: db.s\nCREATE TABLE t (a INT);\n") == "module: db.s"


def test_file_module_prefers_the_header_over_the_path():
    assert file_module("pkg/m.py") == "pkg.m"
    assert file_module("pkg/m.py", "module: custom.name") == "custom.name"
    assert file_module("pkg/m.py", "not a header") == "pkg.m"


def test_stamp_module_sets_the_field_on_every_node():
    kid = Node(Kind.FUNCTION, "f")
    root = Node(Kind.PYMODULE, "pkg.m", "pkg/m.py", children=(kid,))
    [out] = stamp_module([root], "custom.name")
    assert out.module == "custom.name" and out.children[0].module == "custom.name"
    assert out.name == "pkg.m"
