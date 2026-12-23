"""Code contract for shell and PowerShell (rco.lang.common has the shape). Every function is public."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.lang.common import _container, _text, _value
from rco.lang.engine import Scan, doc_before, line_starts, match_paren, norm, scan
from rco.core.model import Kind, Node, SourceFile

SH_EXT = (".sh", ".bash", ".bats", ".ps1")

_SH_FUNC = re.compile(r"(?:function\s+(?P<a>[\w.:-]+)\s*(?:\(\s*\))?|(?P<b>[\w.:-]+)\s*\(\s*\))"
                      r"\s*(?:\{|\(|$)")
_PS_FUNC = re.compile(r"function\s+(?P<a>[\w.:-]+)\s*(?P<params>\([^)]*\))?", re.I)
_POS = re.compile(r"\$(?:\{([1-9]\d*)|([1-9]))")  # $1, ${1}, ${1:-x}
_ARGS = re.compile(r"\$[@*]|\$\{[@*]")
_NAMED = re.compile(r"^[ \t]*(?:(?:local|declare|typeset|readonly)[ \t]+(?:-\w+[ \t]+)*)?([A-Za-z_]\w*)="
                    r"[\"']?\$(?:\{([1-9]\d*)|([1-9]))", re.M)
_SH_CONST = re.compile(r"(?:export\s+|readonly\s+|declare\s+-\w+\s+)?(?P<name>[A-Z][A-Z0-9_]*)=")


class ShellExtractor:
    name: ClassVar[str] = "shell"
    version: ClassVar[str] = "6"

    def claims(self, path: str) -> bool:
        return path.endswith(SH_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        ps = src.path.endswith(".ps1")
        text = _text(src)
        if ps:
            # PowerShell block comments <# ... #> become line comments for the scanner
            text = re.sub(r"<#.*?#>", lambda m: re.sub(r"[^\n]", "#", m.group(0)), text, flags=re.S)
        s = scan(text, "sh")
        nodes: list[Node] = []
        for k in line_starts(s, 0, len(s.code), 0 if ps else _top_depth(s)):
            if ps:
                m = _PS_FUNC.match(s.code, k)
                if m:
                    params = m.group("params") or ""
                    if not params:
                        o = s.code.find("{", m.end())
                        pm = re.search(r"param\s*\(", s.code[o:o + 2000], re.I) if o >= 0 else None
                        if pm and s.code[o + 1:o + pm.start()].strip() == "":
                            p = o + pm.end() - 1
                            params = s.nc[p:match_paren(s.code, p) + 1]
                    nodes.append(Node(Kind.FUNCTION, m.group("a"), sig=norm(params),
                                      doc=doc_before(s, k)))
                continue
            m = _SH_FUNC.match(s.code, k)
            if m and (m.group("a") or m.group("b")) not in ("if", "while", "for", "case"):
                nodes.append(Node(Kind.FUNCTION, m.group("a") or m.group("b"), sig=_usage(s, m.end() - 1),
                                  doc=doc_before(s, k)))
                continue
            m = _SH_CONST.match(s.code, k)
            if m and (k == 0 or s.code[k - 1] == "\n"):
                end = _sh_value_end(s, m.end())
                nodes.append(Node(Kind.CONSTANT, m.group("name"), doc=doc_before(s, k),
                                  attrs=(("value", _value(s, m.end(), end, bare=True)),)))
        # one CONSTANT per name: the first assignment wins
        seen: set[str] = set()
        uniq = []
        for n in nodes:
            key = (n.kind, n.name)
            if key in seen:
                continue
            seen.add(key)
            uniq.append(n)
        return _container(src, "powershell" if ps else "sh", s, uniq)


def _usage(s: Scan, o: int) -> str:
    """The positional parameters a shell function body reads: `($1, $2)`, `(url, dest)` when the body copies
    them into `local url=$1`, and `$@` when it reads them all. A function has no declared parameters;
    one that reads none is `()`. o is the offset of the body's opening `{` or `(`."""
    if o < 0 or s.code[o:o + 1] not in ("{", "("):
        return "()"
    close = match_paren(s.code, o, s.code[o], "}" if s.code[o] == "{" else ")")
    body = s.nc[o + 1:close] if close > o else s.nc[o + 1:]
    used = {int(a or b) for a, b in _POS.findall(body)}
    names: dict[int, str] = {}
    for name, a, b in _NAMED.findall(body):
        names.setdefault(int(a or b), name)
    parts = [names.get(i, f"${i}") for i in range(1, max(used | set(names), default=0) + 1)]
    if _ARGS.search(body):
        parts.append("$@")
    return "(" + ", ".join(parts) + ")"


def _top_depth(s: Scan) -> int:
    """Depth of a shell file's top-level lines: 1 when one `{ ... }` group wraps the whole file.

    nvm.sh opens with `{ # this ensures the entire script is downloaded #` and closes with the
    matching `}` on its last line, so a half-fetched copy runs nothing. Every function inside
    is at brace depth 1; read at depth 0 the file has no function, constant or source node.
    """
    starts = list(line_starts(s, 0, len(s.code), 0))
    if len(starts) == 1 and s.code[starts[0]] == "{" and s.code.rstrip().endswith("}"):
        return 1
    return 0


def _sh_value_end(s: Scan, i: int) -> int:
    j = s.code.find("\n", i)
    return len(s.code) if j < 0 else j
