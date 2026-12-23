"""The string literals an edge rule may read (rco.lang.literals)."""
import re

from rco.lang.engine import scan
from rco.lang.literals import PLAIN, call_literals, string_literals

CALL = re.compile(r"\bload\s*\(")


def _lits(text: str, lang: str = "java", **kw):
    return call_literals(scan(text, lang), CALL, **kw)


def test_a_literal_first_argument_is_read_whole():
    assert _lits('load("a.b"); load( "c.d" , x); load("e.f")') == ["a.b", "c.d", "e.f"]


def test_a_built_or_prefixed_or_empty_argument_is_not_read():
    assert _lits('load("a." + n); load(n); load(""); load(f("a.b")); load("a.b" + "c")') == []
    assert _lits('load($"a.{n}"); load(@"a.b"); load("""a.b""")', "csharp") == []


def test_a_call_in_a_comment_or_a_string_is_not_read():
    assert _lits('// load("a.b")\n/* load("a.b") */ s = "load(\\"a.b\\")";') == []


def test_an_escape_a_line_break_or_a_forbidden_text_is_not_read():
    assert _lits('load("a\\nb")') == []
    assert _lits('load("a$b")', forbid=PLAIN + ("$",)) == []
    assert _lits('load("a$b")') == ["a$b"]


def test_string_literals_lists_plain_strings_in_file_order():
    s = scan("<?php\na = 'x\\y'; b = \"z w\"; // 'no'\n", "php")
    assert string_literals(s) == [("'", "x\\y"), ('"', "z w")]
    assert string_literals(s) == string_literals(s)
