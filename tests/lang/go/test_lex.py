"""rco.lang.go.lex: go scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.go.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "go"


def test_a_raw_string_has_no_escapes():
    s = scan("var a = `x \\ {`; func f() {}\n", "go")
    assert s.code.count("{") == 1 and "func f() {}" in s.code


def test_a_quoted_string_ends_at_a_newline():
    s = scan('var a = "x\nfunc g() {}\n', "go")
    assert "func g() {}" in s.code
