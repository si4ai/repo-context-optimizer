"""rco.lang.sh.lex: sh scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.sh.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "sh"


def test_hash_comments_at_a_word_start_only():
    s = scan("echo $# a#b # c {\nf() { :; }\n", "sh")
    assert len(s.comments) == 1 and "a#b" in s.code and s.code.count("{") == 1


def test_an_escaped_quote_opens_nothing_and_a_substitution_keeps_its_quotes():
    s = scan("echo \\' x\ny=\"$(echo \"}\")\"\ng() { :; }\n", "sh")
    assert "}" in s.code and s.code.count("{") == 1 and "g() { :; }" in s.code
    assert '"}"' not in s.code
