"""The shared helpers of the test-function rules (rco.lang.testfns)."""
import re

from rco.lang.engine import scan
from rco.lang.testfns import FN, Span, anchor_of, body_after, brace_spans, expr_end


def test_anchor_goes_up_over_annotations_and_comments_only():
    text = "int a() { }\n/** doc */\n@Test\n@Tag(\"x\")\n// note\nfun b() { }\n"
    k = text.index("fun b")
    assert text[anchor_of(text, k):].startswith("/** doc */")
    text2 = "@Test fun a() = 1\nfun b() { }\n"
    assert anchor_of(text2, text2.index("fun b")) == text2.index("fun b")
    text3 = "[Fact]\n\npublic void M() { }\n"
    assert anchor_of(text3, text3.index("public")) == text3.index("public")


def test_body_after_finds_a_block_an_expression_or_nothing():
    assert body_after(" { x }", 0) == ("block", 1)
    assert body_after(" -> Int\n    where T: P { x }", 0)[0] == "block"
    assert body_after(": Int\n", 0)[0] == ""
    assert body_after("\nfoo()", 0)[0] == ""
    assert body_after(" = 1", 0, "=")[0] == "expr"
    assert body_after(" => 1;", 0, "=>")[0] == "expr"
    assert body_after(" where T : new() {", 0)[0] == "block"
    assert body_after(";", 0)[0] == ""


def test_an_expression_body_ends_at_a_semicolon_or_at_the_end_of_its_chain():
    assert expr_end(" a(1,\n 2);\nnext", 0, True) == len(" a(1,\n 2);")
    text = " a\n    .b()\nnext()"
    assert text[:expr_end(text, 0, False)] == " a\n    .b()"


def test_brace_spans_reads_header_body_and_kind():
    header = re.compile(r"(?m)^[ \t]*fn[ \t]+(?P<name>\w+)[ \t]*\(")
    s = scan("fn a() { x }\nfn b();\nfn c(\n) {\n}\n", "kotlin")
    got = brace_spans(s, header, lambda *_: FN)
    assert [(x.name, x.kind) for x in got] == [("a", FN), ("c", FN)]
    assert isinstance(got[0], Span) and s.text[got[0].start:got[0].end] == "fn a() { x }"
