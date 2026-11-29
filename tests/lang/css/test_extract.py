"""CSS code contract (rco.lang.css.extract), card 1369.

PDFJS_VIEWER and PDFJS_TEXT_LAYER are excerpts of mozilla/pdf.js
web/pdf_viewer.css and web/text_layer_builder.css at
62f8448934867792e3708bf53d1a912a9a46c21a (Apache-2.0), cut short.
"""
from rco.core.model import Kind, SourceFile
from rco.core.render import _lines
from rco.lang.css.extract import CssExtractor
from rco.lang.engine import scan

PDFJS_VIEWER = '''\
/* Copyright 2014 Mozilla Foundation
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 */
@import url(buttons.css);
@import url(text_layer_builder.css);
/* Ignored in GECKOVIEW: begin */
@import url(annotation_editor_layer_builder.css);
/* Ignored in GECKOVIEW: end */

:root {
  color-scheme: light dark;

  --viewer-container-height: 0;
  --page-margin: 1px auto -8px;
  --focus-ring-outline: var(--focus-outline-width, 2px) solid
    var(--focus-ring-color);
  --loading-icon: url(images/loading.svg);
}

@media screen and (forced-colors: active) {
  :root {
    --pdfViewer-padding-bottom: 9px;
    --page-margin: 8px auto -8px;
  }
}

[data-main-rotation="90"] {
  transform: rotate(90deg) translateX(-100%);
}

.pdfViewer {
  /* Define this variable here and not in :root to avoid to reflow all the UI
     when scaling (see #15929). */
  --scale-factor: 1;

  padding-bottom: var(--pdfViewer-padding-bottom);

  .page {
    direction: ltr;
  }
}

.pdfViewer.removePageBorders .page,
.pdfViewer.scrollHorizontal .spread {
  margin: 0 auto;
}

@keyframes progressIndeterminate {
  0% {
    transform: translateX(0%);
  }
}
'''

PDFJS_TEXT_LAYER = '''\
/* Copyright 2014 Mozilla Foundation */

.textLayer {
  position: absolute;
  background: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg'/>");

  &.highlighting {
    touch-action: none;
  }

  :is(span, br) {
    color: transparent;
  }
}

.textLayer { z-index: 0; }
'''


def _lines_of(path, text):
    out: list[str] = []
    for n in CssExtractor().extract(SourceFile(path, "0", text.encode())):
        _lines(n, 0, out)
    return out


def test_pdfjs_viewer_rules_at_rules_and_root_custom_properties():
    assert _lines_of("web/pdf_viewer.css", PDFJS_VIEWER) == [
        "module web/pdf_viewer.css (css)",
        "  @import url(buttons.css)",
        "  @import url(text_layer_builder.css)",
        "  @import url(annotation_editor_layer_builder.css)",
        "  :root",
        "  --viewer-container-height = 0",
        "  --page-margin = 1px auto -8px",
        "  --focus-ring-outline = var(--focus-outline-width, 2px) solid var(--focus-ring-color)",
        "  --loading-icon = url(images/loading.svg)",
        "  @media screen and (forced-colors: active)",
        "  --pdfViewer-padding-bottom = 9px",
        '  [data-main-rotation="90"]',
        "  .pdfViewer",
        "  .pdfViewer.removePageBorders .page, .pdfViewer.scrollHorizontal .spread",
        "  @keyframes progressIndeterminate",
    ]


def test_docs_come_from_the_comment_above_and_the_file_header():
    (mod,) = CssExtractor().extract(SourceFile("web/pdf_viewer.css", "0", PDFJS_VIEWER.encode()))
    assert mod.kind is Kind.SRCMODULE and mod.doc == "Copyright 2014 Mozilla Foundation"
    by = {n.name: n for n in mod.children}
    assert by["@import url(buttons.css)"].doc == ""  # the license header is the file's doc
    assert by["@import url(annotation_editor_layer_builder.css)"].doc == "Ignored in GECKOVIEW: begin"
    assert by[":root"].doc == "" and by[":root"].kind is Kind.FIELD


def test_nested_rules_are_not_read_and_a_repeated_selector_is_one_line():
    assert _lines_of("web/text_layer_builder.css", PDFJS_TEXT_LAYER) == [
        "module web/text_layer_builder.css (css)",
        "  .textLayer",
    ]


def test_custom_properties_outside_root_host_or_html_are_not_contract():
    css = ".a { --x: 1; }\n:host { --y: 2px !important; }\nhtml, body { --z: red; --w: var(\n  --a,\n  1px\n) }\n"
    assert _lines_of("a.css", css) == [
        "module a.css (css)", "  .a", "  :host", "  --y = 2px", "  html, body", "  --z = red",
        "  --w = var(--a, 1px)"]


def test_double_slash_is_not_a_comment_and_odd_input_never_raises():
    s = scan("a { background: url(http://x/y.png); } // b { }\n", "css")
    assert "http://x/y.png" in s.code and not s.comments
    for text in ("", "}", "{", "a {", "@media (x", "/* open", ':root { --a: "x', "@charset 'u';"):
        mods = CssExtractor().extract(SourceFile("x.css", "0", text.encode()))
        assert mods[0].kind is Kind.SRCMODULE and mods[0].path == "x.css"
    assert _lines_of("x.css", "@charset \"utf-8\";\n@layer base, theme;\n") == [
        "module x.css (css)", '  @charset "utf-8"', "  @layer base, theme"]


def test_claims_css_only():
    assert CssExtractor().claims("web/viewer.css") and not CssExtractor().claims("web/viewer.scss")
