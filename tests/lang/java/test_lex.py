"""rco.lang.java.lex: java scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.java.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "java"


def test_a_text_block_hides_its_braces_and_a_backtick_is_no_quote():
    s = scan('String s = """\n { \\""" }\n"""; ` class A {}\n', "java")
    assert s.code.count("{") == 1 and "class A {}" in s.code
