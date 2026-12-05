"""rco.lang.css.lex: css scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.css.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "css"


def test_a_double_slash_is_text_and_a_block_comment_is_a_comment():
    s = scan("a { background: url(http://x/y.png); } /* { */\n", "css")
    assert "http://x/y.png" in s.code
    assert len(s.comments) == 1 and s.code.count("{") == 1
