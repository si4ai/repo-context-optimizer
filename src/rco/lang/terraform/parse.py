"""HCL masks and blocks for Terraform and OpenTofu files (no LLM, no deps).

rco.lang.engine has no HCL mode: HCL mixes `#`, `//` and `/* */` comments,
`"..."` strings whose `${...}` and `%{...}` templates hold more code (and
more strings), and `<<EOF` / `<<-EOF` heredocs. `mask` builds the same
rco.lang.engine.Scan the other languages read (nc: comments blanked; code:
comments and string bodies blanked; brace depth), so the shared doc
helpers work on it. It never raises: an unclosed string, heredoc or
comment runs to the end of the text.

`blocks` reads the blocks at one depth (`resource "aws_s3_bucket" "logs" {`)
and `attrs` the `name = value` attributes directly inside one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from rco.lang.engine import Scan

_HEREDOC = re.compile(r"<<-?([A-Za-z_][\w-]*)[ \t]*\r?\n")
_BLOCK = re.compile(r'([A-Za-z_][\w-]*)((?:[ \t]+(?:"[^"\n]*"|[A-Za-z_][\w-]*))*)[ \t]*\{')
_LABEL = re.compile(r'"([^"\n]*)"|([A-Za-z_][\w-]*)')
_ATTR = re.compile(r"([A-Za-z_][\w-]*)[ \t]*=(?![=>])")


def _blank(chars: list[str], a: int, b: int) -> None:
    for k in range(a, b):
        if chars[k] != "\n":
            chars[k] = " "


def _string_end(text: str, i: int) -> int:
    """Index after the `"` that closes the string opened at i; templates may nest strings."""
    n = len(text)
    j = i + 1
    while j < n:
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == '"':
            return j + 1
        if c == "\n":
            return j  # HCL strings end at a newline; recover there
        if c in "$%" and text.startswith("{", j + 1) and not text.startswith(c, j - 1):
            j = _template_end(text, j + 2)
            continue
        j += 1
    return n


def _template_end(text: str, j: int) -> int:
    """Index after the `}` that closes a `${` / `%{` template whose body starts at j."""
    n = len(text)
    depth = 1
    while j < n:
        c = text[j]
        if c == '"':
            j = _string_end(text, j)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def mask(text: str) -> Scan:
    """The engine Scan of one HCL file."""
    n = len(text)
    nc, code = list(text), list(text)
    comments: list[tuple[int, int]] = []
    i = 0
    while i < n:
        c = text[i]
        if c == "#" or (c == "/" and text.startswith("/", i + 1)):
            j = text.find("\n", i)
            j = n if j < 0 else j
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if c == "/" and text.startswith("*", i + 1):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if c == '"':
            j = _string_end(text, i)
            _blank(code, i + 1, max(i + 1, j - 1))
            i = j
            continue
        if c == "<":
            m = _HEREDOC.match(text, i)
            if m:
                close = re.compile(r"^[ \t]*" + re.escape(m.group(1)) + r"[ \t]*$", re.M).search(text, m.end())
                e = close.start() if close else n
                _blank(code, m.end(), e)
                i = close.end() if close else n
                continue
        i += 1
    code_s = "".join(code)
    depth: list[int] = []
    d = 0
    for ch in code_s:
        depth.append(d)
        if ch in "{[(":
            d += 1
        elif ch in "}])":
            d = max(0, d - 1)
    return Scan(text, "".join(nc), code_s, tuple(comments), tuple(depth))


@dataclass(frozen=True, slots=True)
class Block:
    type: str
    labels: tuple[str, ...]
    start: int  # the block type's offset
    open: int  # the `{`
    end: int  # after the matching `}`


def _close(s: Scan, i: int) -> int:
    """Index after the `}` matching the `{` at i (brackets of every kind count)."""
    d = s.depth_at(i)
    for j in range(i + 1, len(s.code)):
        if s.code[j] in "}])" and s.depth[j] == d + 1:
            return j + 1
    return len(s.code)


def _line_start(s: Scan, i: int) -> bool:
    k = i - 1
    while k >= 0 and s.code[k] in " \t":
        k -= 1
    return k < 0 or s.code[k] == "\n"


def blocks(s: Scan, lo: int = 0, hi: int | None = None) -> list[Block]:
    """The blocks whose type starts a line at the depth of lo, inside [lo, hi)."""
    hi = len(s.code) if hi is None else hi
    want = s.depth_at(lo)
    out: list[Block] = []
    i = lo
    while i < hi:
        m = _BLOCK.search(s.code, i, hi)
        if not m:
            break
        a = m.start()
        if s.depth_at(a) != want or not _line_start(s, a):
            i = m.start() + 1
            continue
        labels = tuple(g1 if g1 is not None else g2
                       for g1, g2 in _LABEL.findall(s.text[m.start(2):m.end(2)]))
        o = m.end() - 1
        e = _close(s, o)
        out.append(Block(m.group(1), labels, a, o, e))
        i = e
    return out


def attrs(s: Scan, b: Block) -> dict[str, str]:
    """`name = value` directly inside block b: name -> the value's text (comments blanked)."""
    out: dict[str, str] = {}
    want = s.depth_at(b.open) + 1
    i = b.open + 1
    stop = b.end - 1
    while i < stop:
        m = _ATTR.search(s.code, i, stop)
        if not m:
            break
        a = m.start()
        if s.depth_at(a) != want or not (_line_start(s, a) or not s.code[b.open + 1:a].strip()):
            i = a + 1
            continue
        j = m.end()
        while j < stop and not (s.code[j] == "\n" and s.depth[j] == want):
            j += 1
        out.setdefault(m.group(1), s.nc[m.end():j].strip())
        i = j
    return out


def unquote(v: str) -> str:
    """A plain `"..."` value without its quotes; any other expression unchanged."""
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"' and "${" not in v and "%{" not in v:
        return v[1:-1]
    return v


def is_test_file(path: str) -> bool:
    """A `terraform test` or `tofu test` file (`*.tftest.hcl`, `*.tofutest.hcl`)."""
    return path.endswith((".tftest.hcl", ".tofutest.hcl"))


def is_tf(path: str) -> bool:
    """A Terraform or OpenTofu configuration file (`*.tf`, `*.tofu`)."""
    return path.endswith((".tf", ".tofu"))
