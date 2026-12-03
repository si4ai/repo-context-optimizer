"""The script and style parts of a single-file component, blanked in place (rules in rco.lang.sfc)."""
from __future__ import annotations

import re

SFC_EXT = (".vue", ".svelte", ".astro")

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_SCRIPT = re.compile(r"<script(?=[\s>])(?P<attrs>(?:[^>\"']|\"[^\"]*\"|'[^']*')*)>(?P<body>.*?)</script\s*>",
                     re.S | re.I)
_STYLE = re.compile(r"<style(?=[\s>])(?P<attrs>(?:[^>\"']|\"[^\"]*\"|'[^']*')*)>(?P<body>.*?)</style\s*>",
                    re.S | re.I)
_SRC = re.compile(r"<(?:script|style|template)(?=\s)(?:[^>\"']|\"[^\"]*\"|'[^']*')*?\bsrc\s*=\s*"
                  r"(?P<q>[\"'])(?P<src>[^\"']+)(?P=q)", re.I)
_LANG_TS = re.compile(r"\blang\s*=\s*[\"']?(?:ts|tsx|typescript)\b", re.I)
_FRONTMATTER = re.compile(r"\A(?:\ufeff)?\s*---[ \t]*\r?\n(?P<body>.*?)^---[ \t]*\r?$", re.S | re.M)


def _keep(text: str, spans: list[tuple[int, int]]) -> str:
    """text with every char outside spans blanked to a space (newlines kept)."""
    out = [c if c == "\n" else " " for c in text]
    for a, b in spans:
        out[a:b] = text[a:b]
    return "".join(out)


def _no_comments(text: str) -> str:
    return _HTML_COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def script_part(path: str, text: str) -> tuple[str, bool]:
    """(the script blocks and Astro frontmatter of text, all else blanked; True when TypeScript)."""
    clean = _no_comments(text)
    spans: list[tuple[int, int]] = []
    ts = False
    markup = 0  # where markup starts: after an Astro file's frontmatter, so a "<script>" in its code is code
    if path.endswith(".astro"):
        fm = _FRONTMATTER.match(clean)
        if fm:
            spans.append((fm.start("body"), fm.end("body")))
            ts = True
            markup = fm.end()
    for m in _SCRIPT.finditer(clean, markup):
        spans.append((m.start("body"), m.end("body")))
        ts = ts or bool(_LANG_TS.search(m.group("attrs")))
    return _keep(text, spans), ts


def style_part(text: str) -> str:
    """The style blocks of text, all else blanked."""
    clean = _no_comments(text)
    return _keep(text, [(m.start("body"), m.end("body")) for m in _STYLE.finditer(clean)])


def src_refs(text: str) -> list[str]:
    """Each src="..." of a script, style or template block."""
    return [m.group("src") for m in _SRC.finditer(_no_comments(text))]
