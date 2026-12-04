"""rco.lang.php.lex: php scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.php.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "php"


def test_only_the_code_between_the_tags_is_scanned():
    s = scan("<h1>{</h1><?php function f() {} ?><p>{</p>", "php")
    assert s.code.count("{") == 1 and "function f() {}" in s.code


def test_hash_comments_attributes_and_heredocs():
    s = scan("<?php\n# c {\n#[Attr]\n$a = <<<EOT\n{ body\nEOT;\nclass A {}\n", "php")
    assert len(s.comments) == 1 and "#[Attr]" in s.code
    assert s.code.count("{") == 1 and "class A {}" in s.code


def test_a_line_comment_ends_at_the_closing_tag():
    s = scan("<?php // c ?>x<?php class B {}", "php")
    assert "class B {}" in s.code
