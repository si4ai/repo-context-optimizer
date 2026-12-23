"""Doc comment blocks: where each language writes docs, found with its scanner."""
from rco.lang.doccomments import DocStyle, blocks
from rco.registry import doc_comment_blocks, is_doc_comment_path

SLASH = DocStyle(("///", "//!"), ("/**", "/*!"))
HASH = DocStyle(("#",))


def test_consecutive_line_comments_are_one_block_with_the_markers_cut():
    text = "/// Needs `a`.\n/// And `b`.\nfn f() {}\n"
    assert blocks(text, "rust", SLASH) == [(1, 2, "Needs `a`.\nAnd `b`.")]


def test_a_blank_line_ends_a_block():
    text = "/// one\n\n/// two\nfn f() {}\n"
    assert [(a, b) for a, b, _ in blocks(text, "rust", SLASH)] == [(1, 1), (3, 3)]


def test_a_block_comment_is_cut_at_both_ends():
    text = "<?php\n/**\n * Uses `Foo::bar`.\n */\nfunction f() {}\n"
    assert blocks(text, "php", DocStyle(block=("/**",))) == [(2, 4, "\nUses `Foo::bar`.\n")]


def test_a_marker_in_a_string_is_not_a_comment():
    text = 'let s = "/// no `z`";\n/** yes */\n'
    assert blocks(text, "rust", SLASH) == [(2, 2, "yes")]


def test_only_the_style_markers_count():
    text = "// plain\n/* plain */\n/** doc */\nint f();\n"
    assert blocks(text, "c", SLASH) == [(3, 3, "doc")]


def test_a_shebang_is_not_a_doc_comment():
    text = "#!/bin/sh\n# run `x`\nf() { :; }\n"
    assert blocks(text, "sh", HASH) == [(2, 2, "run `x`")]


def test_the_registry_reads_the_doc_comments_of_a_language_with_a_style():
    assert doc_comment_blocks("src/a.rs", "/// run @@x@@\nfn f() {}\n".replace("@@", chr(96))) == [(1, 1, "run " + chr(96) + "x" + chr(96))]
    assert is_doc_comment_path("a/b.java") and is_doc_comment_path("run.sh")


def test_a_file_without_a_doc_comment_style_gives_no_blocks():
    assert doc_comment_blocks("a.css", "/** x */\n") == []
    assert doc_comment_blocks("README.md", "# x\n") == []
    assert not is_doc_comment_path("a.css") and not is_doc_comment_path("Makefile")
