"""Doc comments of source files: the comment blocks a language writes docs in.

A language gives the registry a `DocStyle`; `blocks(text, lex, style)` returns the
doc comment blocks of a file as (first line, last line, text), found with the
language's scanner, so a comment marker inside a string is not a comment. A run
of line comments on consecutive lines is one block. Used for the backtick names
a doc comment writes (rco.core.doclinks); the Python docstring reader is
rco.core.doclinks.mentions.docstring_mentions.
"""
from __future__ import annotations

from dataclasses import dataclass

from rco.lang.engine import scan


@dataclass(frozen=True, slots=True)
class DocStyle:
    """Markers a doc comment starts with: `line` ("///", "#") and `block` ("/**")."""
    line: tuple[str, ...] = ()
    block: tuple[str, ...] = ()



def _clean(raw: str, style: DocStyle) -> str:
    out = []
    for ln in raw.split("\n"):
        t = ln.strip()
        if t.endswith("*/"):
            t = t[:-2]
        for mark in sorted(style.line, key=len, reverse=True):
            if t.startswith(mark):
                t = t[len(mark):]
                break
        else:
            t = t.lstrip("/").lstrip("*").lstrip("!")
        out.append(t.strip())
    return "\n".join(out)


def blocks(text: str, lex: str, style: DocStyle) -> list[tuple[int, int, str]]:
    """Doc comment blocks of text as (first line, last line, text), lines 1-based."""
    found: list[tuple[int, int, str]] = []
    last_end = -1
    for a, b in scan(text, lex).comments:
        raw = text[a:b].rstrip("\n")
        if any(raw.startswith(m) for m in style.block) and raw.endswith("*/") and len(raw) > 4:
            kind = "block"
        elif any(raw.startswith(m) for m in style.line) and not raw.startswith("#!"):
            kind = "line"
        else:
            last_end = -1
            continue
        first = text.count("\n", 0, a) + 1
        last = first + raw.count("\n")
        if kind == "line" and found and last_end >= 0 and text[last_end:a].strip() == "" \
                and text.count("\n", last_end, a) == 1 and found[-1][1] == first - 1:
            f0, _l0, t0 = found[-1]
            found[-1] = (f0, last, t0 + "\n" + _clean(raw, style))
        else:
            found.append((first, last, _clean(raw, style)))
        last_end = b if kind == "line" else -1
    return found
