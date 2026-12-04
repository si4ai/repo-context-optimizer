"""rco.lang.c.lex: c scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.c.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "c"


def test_a_raw_string_has_no_escapes_and_hides_its_braces():
    s = scan('x = R"d(a { \\" b)d"; int y;\n', "c")
    assert "{" not in s.code and "int y;" in s.code


def test_a_char_literal_and_a_backtick():
    s = scan("char c = '{'; `\nint z;\n", "c")
    assert "{" not in s.code and "int z;" in s.code


def test_a_string_ends_at_a_newline():
    s = scan('s = "abc\nint w { }\n', "c")
    assert "int w { }" in s.code
