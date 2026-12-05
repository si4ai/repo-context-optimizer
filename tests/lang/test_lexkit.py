"""rco.lang.lexkit: what a language's scanner rules are made of."""
from rco.lang.lexkit import Ctx, Lexer, backtick_name, blank, line_end, text_block


def _ctx(text):
    return Ctx(text, len(text), list(text), list(text), [])


def test_blank_keeps_newlines():
    chars = list("ab\ncd")
    blank(chars, 0, 4)
    assert "".join(chars) == "  \n d"


def test_line_end():
    assert line_end("ab\ncd", 0, 5) == 2 and line_end("abc", 0, 3) == 3


def test_a_text_block_and_a_backtick_name():
    cx = _ctx('"""a { \\""" }"""x')
    assert text_block(cx, 0) == 16 and "{" not in "".join(cx.code)
    assert text_block(_ctx('"a"'), 0) == -1
    cx = _ctx("`a b` c")
    assert backtick_name(cx, 0) == 5 and "".join(cx.code) == "`___` c"
    assert backtick_name(_ctx("`a\nb`"), 0) == 5  # a newline first: no name, to the end


def test_the_plain_lexer_defaults():
    lx = Lexer("x")
    assert lx.line_comment and lx.block_comment and not lx.nested_comments and not lx.one_line
    assert lx.head is None and lx.strings is None and lx.whole is None
