"""rco.lang.swift.lex: swift scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.swift.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "swift"


def test_raw_strings_interpolation_and_a_quote_that_opens_nothing():
    s = scan('let a = #"{ "x" }"#; let b = "\\( d["}"] )"; let c = \'x; func f() {}\n', "swift")
    assert s.code.count("{") == 1 and "func f() {}" in s.code
