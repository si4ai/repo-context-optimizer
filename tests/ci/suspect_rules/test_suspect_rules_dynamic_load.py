"""rco suspects reads a run-time-built load in JavaScript, PHP and Ruby (dyn-import, ruby-eval)."""
import pytest

from rco.ci import suspects


def _fired(path: str, text: str) -> set[str]:
    return {h.rule for h in suspects.scan_text(path, text, False)}


@pytest.mark.parametrize("path,line", [
    ("a.js", "const m = require(name);\n"),
    ("a.js", "const m = await import(spec);\n"),
    ("a.ts", "const m = require(path.join(dir, name));\n"),
    ("a.php", "<?php include $file;\n"),
    ("a.php", "<?php require_once($path);\n"),
    ("a.php", "<?php require $x;\n"),
    ("a.rb", "klass = Object.const_get(name)\n"),
    ("a.rb", "klass = const_get name\n"),
    ("a.rb", "klass = params.fetch(:k).constantize\n"),
    ("a.rb", "klass = name.safe_constantize\n"),
])
def test_a_load_by_a_built_name_is_listed(path, line):
    assert "dyn-import" in _fired(path, line)


@pytest.mark.parametrize("path,line", [
    ("a.js", "const m = require('x');\nconst n = import('./y');\nconst q = require(\"z\");\n"),
    ("a.js", "const m = import(`./z`);\n"),
    ("a.js", "const m = require(\n  'x');\n"),
    ("a.php", "<?php require 'a.php';\ninclude __DIR__ . '/b.php';\n"),
    ("a.rb", "Object.const_get('Foo')\nconst_get(:Foo)\n'Foo'.constantize\n"),
])
def test_a_spelled_out_load_is_not_listed(path, line):
    assert "dyn-import" not in _fired(path, line)


@pytest.mark.parametrize("line", ["eval code\n", "\x4bernel.eval(src)\n", "binding.eval(src)\n", "eval payload # run it\n"])
def test_ruby_eval_of_a_built_value_is_listed(line):
    assert "ruby-eval" in _fired("a.rb", line)


@pytest.mark.parametrize("line", ["eval 'x = 1'\n", "evaluate foo\n", "x.eval_it\n", "# eval code\n"])
def test_ruby_eval_of_a_literal_or_a_longer_name_is_not_listed(line):
    assert "ruby-eval" not in _fired("a.rb", line)


def test_the_same_text_gives_the_same_hits():
    text = "const m = require(name);\n<?php include $f;\n"
    assert suspects.scan_text("a.js", text, False) == suspects.scan_text("a.js", text, False)
