"""CLI commands and flags for swift-argument-parser (tree-contract section 6).

Read from one file, nothing compiled or run. A type that conforms to `ParsableCommand` (or
`AsyncParsableCommand`) is a COMMAND named by `commandName:` of its `CommandConfiguration` or its
type name in kebab case; `subcommands: [Serve.self]` mounts the type under it (`shop serve`). Its
`@Flag` and `@Option` properties are FLAG children (`--port`, with short `-p` for `.shortAndLong` or
`.customShort("p")`; `.customLong("x")` renames it) and `@Argument` properties are named by the
property. The help text is `help:`; the command's is `abstract:`. A file that names none of these
gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.cmdtext import kebab, split_commas, strings, unique
from rco.lang.engine import find_open, match_brace, match_paren, scan

_TYPE = re.compile(r"\b(?:struct|class|enum|actor)\s+(\w+)\s*:[^{]*\b(?:Async)?ParsableCommand\b")
_CONF = re.compile(r"\bCommandConfiguration\s*\(")
_PROP = re.compile(r"@(Flag|Option|Argument)\b")
_VAR = re.compile(r"\b(?:var|let)\s+(\w+)")
_HELP = re.compile(r"\bhelp\s*:\s*(?:ArgumentHelp\s*\(\s*)?\"((?:\\.|[^\"\\])*)\"")
_NAME = re.compile(r"\bname\s*:\s*(\[[^\]]*\]|\.\w+(?:\([^)]*\))?)")
_KEY = re.compile(r"\b(\w+)\s*:\s*")


def _flag(kind: str, args: str, var: str) -> Node:
    hm = _HELP.search(args)
    doc = hm.group(1) if hm else ""
    if kind == "Argument":
        return Node(Kind.FLAG, kebab(var), doc=doc)
    nm = _NAME.search(args)
    spec = nm.group(1) if nm else ".long"
    long, short = "", ""
    for part in re.findall(r"\.(\w+)(?:\(\s*\"([^\"]*)\")?", spec):
        what, arg = part
        if what in ("long", "shortAndLong"):
            long = "--" + kebab(var)
        if what in ("short", "shortAndLong"):
            short = "-" + var[:1]
        if what == "customLong" and arg:
            long = "--" + arg
        if what == "customShort" and arg:
            short = "-" + arg
    long = long or ("" if short else "--" + kebab(var))
    attrs = (("short", short),) if short and long else ()
    return Node(Kind.FLAG, long or short, doc=doc, attrs=attrs)


def _types(s) -> list[dict]:
    out: list[dict] = []
    for m in _TYPE.finditer(s.code):
        o = find_open(s.code, m.end(), stops=";")
        if o < 0:
            continue
        end = match_brace(s.code, o)
        name, doc, subs = kebab(m.group(1)), "", []
        cm = _CONF.search(s.code, o, end)
        if cm:
            close = match_paren(s.code, cm.end() - 1)
            for part in split_commas(s.nc[cm.end():close]) if close > 0 else []:
                key, _, val = part.partition(":")
                key = key.strip()
                if key == "commandName" and strings(val):
                    name = strings(val)[0]
                elif key in ("abstract", "discussion") and strings(val) and not doc:
                    doc = strings(val)[0]
                elif key == "subcommands":
                    subs = re.findall(r"(\w+)\.self", val)
        flags: list[Node] = []
        for pm in _PROP.finditer(s.code, o, end):
            p = pm.end()
            args = ""
            if s.code[p:p + 1] == "(":
                close = match_paren(s.code, p)
                args = s.nc[p + 1:close] if close > p else ""
                p = close + 1
            vm = _VAR.search(s.code, p, min(end, p + 200))
            if vm:
                flags.append(_flag(pm.group(1), args, vm.group(1)))
        out.append({"type": m.group(1), "name": name, "doc": doc, "subs": subs, "flags": tuple(unique(flags))})
    return out


def _commands(s) -> list[Node]:
    types = _types(s)
    by_type = {t["type"]: t for t in types}
    children = {c for t in types for c in t["subs"]}
    out: list[Node] = []

    def walk(t: dict, prefix: str, seen: frozenset[str]) -> None:
        full = f"{prefix} {t['name']}".strip()
        out.append(Node(Kind.COMMAND, full, doc=t["doc"], children=t["flags"]))
        for sub in t["subs"]:
            if sub in by_type and sub not in seen:
                walk(by_type[sub], full, seen | {sub})

    for t in types:
        if t["type"] not in children:
            walk(t, "", frozenset({t["type"]}))
    return unique(out)


def _extract(src: SourceFile) -> list[Node]:
    if b"ParsableCommand" not in src.data:
        return []
    try:
        s = scan(textio.decode_outside(src.data), "swift")
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in _commands(s)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class SwiftCliExtractor:
    name: ClassVar[str] = "swiftcli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".swift")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
