"""Extract code mentions from Markdown docs, Python docstrings and the doc comments of other languages."""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterable, Iterator, Mapping, Sequence

from rco.core import textio
from rco.core.doclinks.types import Mention, Span, _PY, _word, is_doc_path
from rco.registry import doc_comment_blocks, is_doc_comment_path

# ------------------------------------------------------------ doc mentions

DOC_CODE = (__package__, "rco.lang.doccomments", "rco.registry")  # the code a stored mention list depends on
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)")
_HEAD = re.compile(r"^\s{0,3}#{1,6}\s")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_ROW = re.compile(r"^\s*\|")
_TICK = re.compile(r"(`+)(.+?)\1")
_TOKEN = re.compile(r"(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|ANY)\s+/[^\s`'\"),]*"
                    r"|--?[A-Za-z][\w-]*"
                    r"|/[A-Za-z{<:][^\s`'\"),]*"
                    r"|[A-Za-z_][\w./-]*")
_PY_FENCES = frozenset({"python", "py", "pycon", "python3"})
_TEXT_FENCES = frozenset({  # a fence tagged one of these is output or a command line, not code
    "sh", "bash", "shell", "zsh", "fish", "console", "terminal", "powershell", "ps1", "cmd", "bat",
    "text", "txt", "plain", "diff", "log", "output", "http", "mermaid"})


def _chunk_mentions(text: str, span: Span, heading: tuple[str, ...], fenced: bool,
                    python: bool, near: tuple[str, ...] = (),
                    code: bool = False) -> Iterator[Mention]:
    words: list[str] = []
    found = list(_TOKEN.finditer(text))
    for m in found:
        tok = m.group(0).rstrip(".:,;")
        after = text[m.end():m.end() + 1]
        if after == "(" and not tok.startswith("-"):
            tok += "()"
        yield Mention(tok, span, tuple(words), heading, fenced, python, len(found) == 1, near, code)
        if not tok.startswith(("-", "/")) and not tok.endswith("()"):
            words.append(_word(tok))


def _block_end(lines: list[str], i: int, item: bool) -> int:
    """Last line index of the paragraph (or list item) that starts at or holds line i."""
    j = i
    while j + 1 < len(lines):
        nxt = lines[j + 1]
        if not nxt.strip() or _HEAD.match(nxt) or _FENCE.match(nxt) or _ROW.match(nxt):
            break
        if _ITEM.match(nxt):
            break
        if item and not nxt.startswith((" ", "\t")):
            break
        j += 1
    return j


def _item_start(lines: list[str], i: int) -> tuple[int, bool]:
    """(first line index, is a list item) of the block that holds line i."""
    if _ITEM.match(lines[i]):
        return i, True
    k = i
    while k > 0 and lines[k][:1] in (" ", "\t") and lines[k - 1].strip() \
            and not _HEAD.match(lines[k - 1]) and not _FENCE.match(lines[k - 1]):
        k -= 1
        if _ITEM.match(lines[k]):
            return k, True
    return _block_start(lines, i), False


def _block_start(lines: list[str], i: int) -> int:
    j = i
    while j > 0:
        prev = lines[j - 1]
        if (not prev.strip() or _HEAD.match(prev) or _FENCE.match(prev) or _ROW.match(prev)
                or _ITEM.match(lines[j])):
            break
        j -= 1
    return j


def markdown_mentions(path: str, text: str) -> list[Mention]:
    """Every name written as code in a Markdown file, with the span that holds it."""
    lines = text.split("\n")
    out: list[Mention] = []
    heading: tuple[str, ...] = ()
    i = 0
    while i < len(lines):
        ln = lines[i]
        f = _FENCE.match(ln)
        if f:
            mark, lang = f.group(1), f.group(2).lower()
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith(mark):
                j += 1
            end = min(j, len(lines) - 1)
            span = Span(path, i + 1, end + 1)
            for body in lines[i + 1:end if j < len(lines) else end + 1]:
                out.extend(_chunk_mentions(body, span, heading, True, lang in _PY_FENCES, (),
                                           bool(lang) and lang not in _TEXT_FENCES))
            i = end + 1
            continue
        if _HEAD.match(ln):
            heading = tuple(w for c in _TICK.finditer(ln) for w in _plain_words(c.group(2)))
            span = Span(path, i + 1, i + 1)
        elif "`" not in ln:
            i += 1
            continue
        elif _ROW.match(ln):
            span = Span(path, i + 1, i + 1)
        else:
            s, item = _item_start(lines, i)
            e = _block_end(lines, s, item)
            span = Span(path, s + 1, e + 1)
            out.extend(_span_mentions([lines[li] for li in range(s, e + 1)], span, heading))
            i = e + 1
            continue
        out.extend(_span_mentions([ln], span, heading))
        i += 1
    return out


def _span_mentions(lines: list[str], span: Span, heading: tuple[str, ...]) -> list[Mention]:
    """Mentions of the backtick chunks of one span; each chunk knows the earlier chunks' words
    (`rco pack` refuses `--budget`: the flag is read under `rco pack`)."""
    out: list[Mention] = []
    near: list[str] = []
    for ln in lines:
        for c in _TICK.finditer(ln):
            out.extend(_chunk_mentions(c.group(2), span, heading, False, False, tuple(near)))
            near.extend(_plain_words(c.group(2)))
    return out


def _plain_words(text: str) -> list[str]:
    return [_word(t) for t in _TOKEN.findall(text) if not t.startswith(("-", "/"))]


def docstring_mentions(path: str, text: str) -> list[Mention]:
    """Names in backticks inside the Python docstrings of a file (module, class, def)."""
    if "`" not in text:
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    out: list[Mention] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        if not body or not isinstance(body[0], ast.Expr):
            continue
        c = body[0].value
        if not (isinstance(c, ast.Constant) and isinstance(c.value, str)) or "`" not in c.value:
            continue
        span = Span(path, c.lineno, c.end_lineno or c.lineno)
        for t in _TICK.finditer(c.value):
            out.extend(_chunk_mentions(t.group(2), span, (), False, True))
    return out


def comment_mentions(path: str, text: str) -> list[Mention]:
    """Names in backticks inside the doc comments of a source file in a language with a doc style."""
    if "`" not in text:
        return []
    out: list[Mention] = []
    for first, last, body in doc_comment_blocks(path, text):
        span = Span(path, first, last)
        for t in _TICK.finditer(body):
            out.extend(_chunk_mentions(t.group(2), span, (), False, True))
    return out


def _mentions_of(path: str, data: bytes) -> list[Mention]:
    if is_doc_path(path):
        return markdown_mentions(path, textio.decode_outside(data))
    if path.endswith(_PY):
        return docstring_mentions(path, textio.decode_outside(data))
    if is_doc_comment_path(path):
        return comment_mentions(path, textio.decode_outside(data))
    return []


def _mention_obj(m: Mention) -> list:
    return [m.raw, m.span.start, m.span.end, list(m.words), list(m.heading), m.fenced, m.python,
            m.alone, list(m.near), m.code]


def _mention_of(path: str, o: list) -> Mention:
    return Mention(o[0], Span(path, o[1], o[2]), tuple(o[3]), tuple(o[4]), o[5], o[6], o[7],
                   tuple(o[8]), o[9])


def doc_mentions(files: Mapping[str, bytes]) -> list[Mention]:
    """Mentions in every doc file and Python docstring of files (path -> bytes).

    For a Sources, each file's mentions are kept by its blob id (card 1582), so a file
    with stored mentions is not read."""
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    out: list[Mention] = []
    want = [p for p in sorted(files) if is_doc_path(p) or p.endswith(_PY) or is_doc_comment_path(p)]
    if isinstance(files, Sources):  # every file's mentions in one cache batch (card 1599);
        # the files with no stored mentions are read in one git call
        got = files.reader.like(DocReader).views(
            "doc_mentions", {p: [p, files.blob(p)] for p in want},
            lambda p: [_mention_obj(m) for m in _mentions_of(p, files[p])],
            code=DOC_CODE, prefetch=files.fetch)
        for path in want:
            out.extend(_mention_of(path, o) for o in got[path])
        return out
    for path in want:
        out.extend(_mentions_of(path, files[path]))
    return out
