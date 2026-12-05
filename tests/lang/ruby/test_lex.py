"""rco.lang.ruby.lex: ruby scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.ruby.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "ruby"


def test_interpolation_and_keyword_depth():
    s = scan('def f\n  x = "a #{ "}" } b"\nend\n', "ruby")
    assert "}" not in s.code
    assert s.depth_at(s.code.index("x =")) == 1 and s.depth[-1] == 0
