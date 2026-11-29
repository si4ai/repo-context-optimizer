"""CSS import edges (rco.lang.css.edges), card 1369: @import and url() of a stylesheet.

The @import lines are those of mozilla/pdf.js web/viewer.css and
web/pdf_viewer.css at 62f8448934867792e3708bf53d1a912a9a46c21a.
"""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_pdfjs_imports_resolve_relative_to_the_file():
    files = {
        "web/viewer.css": ('@import url(chrome://global/skin/design-system/tokens-brand.css) -moz-pref(\n'
                           '  "pdfjs.enableNova"\n);\n@import url(pdf_viewer.css);\n'
                           '@import url(digital_signature_properties.css);\n'),
        "web/pdf_viewer.css": "@import url(buttons.css);\n@import url(text_layer_builder.css);\n",
        "web/buttons.css": "", "web/text_layer_builder.css": "", "web/digital_signature_properties.css": "",
    }
    assert _edges(files, "web/viewer.css") == ("web/digital_signature_properties.css", "web/pdf_viewer.css")
    assert _edges(files, "web/pdf_viewer.css") == ("web/buttons.css", "web/text_layer_builder.css")


def test_quoted_imports_parent_dirs_and_url_of_a_stylesheet_only():
    files = {
        "ui/app/main.css": ('@import "../lib/theme.css";\n@import \'parts/a.css\' screen;\n'
                            '.x { background: url("../img/bg.png"); }\n'
                            '.y { --sheet: url(../lib/extra.css?v=2#top); }\n'),
        "ui/lib/theme.css": "", "ui/app/parts/a.css": "", "ui/img/bg.png": "", "ui/lib/extra.css": "",
    }
    assert _edges(files, "ui/app/main.css") == ("ui/app/parts/a.css", "ui/lib/extra.css", "ui/lib/theme.css")


def test_no_edge_from_comments_strings_schemes_root_paths_or_missing_files():
    files = {
        "a.css": ('/* @import url(b.css); */\n.q::after { content: "@import url(b.css)"; }\n'
                  '@import url(//cdn.example/c.css);\n@import url(/abs.css);\n@import url(missing.css);\n'
                  '@import url(data:text/css,x);\n'),
        "b.css": "", "abs.css": "", "c.css": "",
    }
    assert _edges(files, "a.css") == ()


def test_crlf_gives_the_same_edges():
    lf = {"web/pdf_viewer.css": "@import url(buttons.css);\n@import \"menu.css\";\n",
          "web/buttons.css": "", "web/menu.css": ""}
    crlf = {k: v.replace("\n", "\r\n") for k, v in lf.items()}
    assert _edges(crlf, "web/pdf_viewer.css") == _edges(lf, "web/pdf_viewer.css") == (
        "web/buttons.css", "web/menu.css")
