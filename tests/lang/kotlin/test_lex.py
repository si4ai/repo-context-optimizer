"""rco.lang.kotlin.lex: kotlin scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.kotlin.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "kotlin"


def test_a_template_may_hold_quotes_and_braces():
    s = scan('val s = "a ${ m["}"] } b"; fun f() {}\n', "kotlin")
    assert s.code.count("{") == 1 and "fun f() {}" in s.code


def test_block_comments_nest_and_backtick_names_stay_identifiers():
    s = scan("/* a /* b */ { */ fun `a {b`() {}\n", "kotlin")
    assert len(s.comments) == 1 and s.code.count("{") == 1 and "`____`" in s.code
