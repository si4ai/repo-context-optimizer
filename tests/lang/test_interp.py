"""Code inside string interpolations made visible to name matching (rco.lang.interp)."""
from rco.lang.engine import Scan
from rco.lang.interp import visible
import re


def test_visible_copies_the_interpolation_body_and_keeps_the_length():
    text = 'x = "a #{get(k)} b"'
    code = 'x = "            "'
    s = Scan(text, text, code, (), ())
    got = visible(s, re.compile(r"#\{"), "{", "}")
    assert len(got) == len(code)
    assert "get(k)" in got


def test_visible_leaves_text_outside_interpolations_blank():
    text = 'x = "plain get"'
    code = 'x = "         "'
    s = Scan(text, text, code, (), ())
    assert "get" not in visible(s, re.compile(r"#\{"), "{", "}")
