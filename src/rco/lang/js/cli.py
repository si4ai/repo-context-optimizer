"""CLI commands and flags for commander and yargs programs.

Read from one file, nothing run. Each `.command("name ...")` or
`new Command("name")` is a COMMAND named by the first word of that string
(`serve`, or `shop serve` when `program.name("shop")` is in the file and
the command is chained off that program). `.description("...")` is its doc.
`.option("-p, --port <n>", ...)` and `.option("--verbose")` (and yargs
`.option("port", ...)`) are FLAG children; the long form is `--port`, and a
leading short form is the `short` attr. Test files are skipped.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_STR = re.compile(r"""(['"])((?:\\.|(?!\1).)*)\1""")
_CMD = re.compile(r"""(?:\.command|new\s+Command)\s*\(""")
_NAME = re.compile(r"""\.name\s*\(""")
_DESC = re.compile(r"""\.description\s*\(""")
_OPT = re.compile(r"""\.option\s*\(""")
_TEST = re.compile(r"(?:^|/)(?:__tests__/|.*\.(?:test|spec)\.[cm]?[jt]sx?$)")


def _strings(s: str) -> list[str]:
    return [m.group(2) for m in _STR.finditer(s)]


def _args(s, open_paren: int) -> str:
    close = match_paren(s.code, open_paren)
    return s.nc[open_paren + 1:close] if close > open_paren else ""


def _flag(argtext: str) -> Node | None:
    strs = _strings(argtext)
    if not strs:
        return None
    raw = strs[0]
    # commander: "-p, --port <n>" or "--verbose"; yargs: "port"
    long, short = "", ""
    for part in raw.split(","):
        part = part.strip().split()[0] if part.strip() else ""
        if part.startswith("--"):
            long = part
        elif part.startswith("-") and len(part) == 2:
            short = part
        elif part and not part.startswith("-"):
            long = "--" + part
    if not long:
        return None
    attrs = (("short", short),) if short else ()
    typ = ""
    if "<" in raw or "[" in raw:
        typ = "type=value"
    return Node(Kind.FLAG, long, sig=typ, attrs=attrs)


def _commands(s) -> list[Node]:
    code = s.code
    root = ""
    for m in _NAME.finditer(code):
        strs = _strings(_args(s, m.end() - 1))
        if strs:
            root = strs[0].split()[0]
            break
    found: list[tuple[int, str, str]] = []  # start, name, doc
    flags_at: list[tuple[int, Node]] = []
    for m in _CMD.finditer(code):
        strs = _strings(_args(s, m.end() - 1))
        if not strs:
            continue
        name = strs[0].split()[0]
        doc = strs[1] if len(strs) > 1 else ""  # yargs: (cmd, desc, ...)
        found.append((m.start(), name, doc))
    for m in _DESC.finditer(code):
        strs = _strings(_args(s, m.end() - 1))
        if not strs or not found:
            continue
        at = m.start()
        prior = [i for i, (st, _, _) in enumerate(found) if st < at]
        if prior:
            i = prior[-1]
            st, n, d = found[i]
            if not d:
                found[i] = (st, n, strs[0])
    for m in _OPT.finditer(code):
        n = _flag(_args(s, m.end() - 1))
        if n is not None:
            flags_at.append((m.start(), n))

    out: list[Node] = []
    for i, (start, name, doc) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else len(code)
        kids = [f for at, f in flags_at if start < at < end]
        # drop flags after a semicolon that ends the chain? keep simple: all until next command
        full = f"{root} {name}" if root and name != root else name
        seen: set[str] = set()
        uniq = []
        for f in kids:
            if f.name not in seen:
                seen.add(f.name)
                uniq.append(f)
        out.append(Node(Kind.COMMAND, full, doc=doc, children=tuple(uniq)))
    return out


class JsCliExtractor:
    name: ClassVar[str] = "jscli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith((".js", ".ts", ".mjs", ".cjs", ".jsx", ".tsx")) and not _TEST.search(path)

    def extract(self, src: SourceFile) -> list[Node]:
        if not self.claims(src.path):
            return []
        data = src.data
        if b".command(" not in data and b"new Command(" not in data:
            return []
        try:
            s = scan(textio.decode_outside(src.data), "js")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                    for n in _commands(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
