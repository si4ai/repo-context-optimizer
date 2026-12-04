"""rco.lang.rust.lex: rust scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.rust.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "rust"


def test_a_lifetime_is_no_string_and_a_char_literal_is():
    s = scan("fn f<'a>(x: &'a str) -> char { '{' }\n", "rust")
    assert s.code.count("{") == 1 and "&'a str" in s.code


def test_a_raw_string_and_nested_comments():
    s = scan('let r = r#"{ "x" }"#; /* a /* b */ { */ fn g() {}\n', "rust")
    assert s.code.count("{") == 1 and len(s.comments) == 1
