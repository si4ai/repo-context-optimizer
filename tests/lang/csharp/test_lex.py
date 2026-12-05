"""rco.lang.csharp.lex: csharp scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.csharp.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "csharp"


def test_a_preprocessor_line_is_neither_code_nor_doc():
    s = scan("#region R {\nclass A {}\n", "csharp")
    assert "region" not in s.code and "region" not in s.nc and s.comments == ()


def test_raw_and_verbatim_strings():
    s = scan('var a = """x { "" y"""; var b = @"c "" {"; class B {}\n', "csharp")
    assert s.code.count("{") == 1 and "class B {}" in s.code
