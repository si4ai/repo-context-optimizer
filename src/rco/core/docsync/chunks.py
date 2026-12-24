"""Markdown chunk scanning for doc files."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from rco.core import textio
from rco.core.doclinks import (
    Span,
    _FENCE,
    _TICK,
    is_doc_path,
)

from rco.core.docsync.paths import _ignored

# ------------------------------------------------------------ Markdown chunk scanning

@dataclass(frozen=True)
class _Chunk:
    path: str
    span: Span
    text: str
    fenced: bool
    fence_lang: str


def _scan_markdown_chunks(files: Mapping[str, bytes],
                          ignore: Sequence[str]) -> list[_Chunk]:
    """Extract inline backtick spans and fenced code blocks from non-ignored Markdown files.

    Cached in the facts store when `files` is a Sources mapping (zero duplicate blob reads).
    """
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    if isinstance(files, Sources):
        got = files.reader.like(DocReader).cached(
            "markdown_chunks",
            [files.key(), list(ignore)],
            lambda: [
                [c.path, c.span.start, c.span.end, c.text, c.fenced, c.fence_lang]
                for c in _scan_markdown_chunks_uncached(files, ignore)
            ],
            code=("rco.core.docsync",),  # stable cache key across the package split
        )
        return [_Chunk(p, Span(p, s, e), t, f, lang) for p, s, e, t, f, lang in got]
    return _scan_markdown_chunks_uncached(files, ignore)


def _scan_markdown_chunks_uncached(files: Mapping[str, bytes],
                                   ignore: Sequence[str]) -> list[_Chunk]:
    out: list[_Chunk] = []
    for path in sorted(files):
        if not is_doc_path(path) or _ignored(path, ignore):
            continue
        text = textio.decode_outside(files[path])
        lines = text.split("\n")
        i = 0
        while i < len(lines):
            fm = _FENCE.match(lines[i])
            if fm:
                fence_ch = fm.group(1)[0]
                fence_len = len(fm.group(1))
                lang = (fm.group(2) or "").strip().lower()
                start = i + 1
                body: list[str] = []
                i += 1
                while i < len(lines):
                    end_m = _FENCE.match(lines[i])
                    if end_m and end_m.group(1)[0] == fence_ch and len(end_m.group(1)) >= fence_len:
                        i += 1
                        break
                    body.append(lines[i])
                    i += 1
                end = i
                if body:
                    out.append(_Chunk(path, Span(path, start, end), "\n".join(body), True, lang))
                continue
            ln = lines[i]
            if "`" in ln:
                for tm in _TICK.finditer(ln):
                    chunk_text = tm.group(2).strip()
                    if chunk_text:
                        out.append(_Chunk(path, Span(path, i + 1, i + 1), chunk_text, False, ""))
            i += 1
    return out
