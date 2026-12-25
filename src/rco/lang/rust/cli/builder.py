from __future__ import annotations

import re
from rco.lang.engine import (doc_before, find_open, line_starts, match_brace, match_paren,
                             scan)
from rco.core.model import Kind, Node, SourceFile

from .attrs import _CHAR, _CMD_NEW, _ARG_NEW, _strings, _flag_from_arg

def _parse_arg_new(s, open_p: int) -> Node | None:
    close = match_paren(s.code, open_p)
    if close < open_p:
        return None
    strs = _strings(s.nc[open_p + 1:close])
    if not strs:
        return None
    name = strs[0]
    # chain after Arg::new(...)
    i = close + 1
    flags: set[str] = set()
    kv: dict[str, str] = {}
    typ = ""
    doc = ""
    while True:
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        if i >= len(s.code) or s.code[i] != ".":
            break
        m = re.match(r"\.(\w+)\s*\(", s.code[i:])
        if not m:
            break
        p = i + m.end() - 1
        e = match_paren(s.code, p)
        if e < p:
            break
        meth = m.group(1)
        inner = s.nc[p + 1:e]
        strs = _strings(inner)
        ch = _CHAR.search(inner)
        if meth == "long":
            kv["long"] = strs[0] if strs else inner.strip().strip("\"'")
        elif meth == "short":
            kv["short"] = ch.group(1) if ch else (strs[0] if strs else inner.strip().strip("\"'"))
        elif meth in ("help", "about"):
            doc = strs[0] if strs else doc
        elif meth in ("value_name",):
            typ = strs[0] if strs else typ
        elif meth == "action":
            if "SetTrue" in inner or "Count" in inner:
                typ = typ or "action=store_true"
        i = e + 1
    if "long" in kv or "short" in kv:
        flags.add("long") if "long" in kv else None
        flags.add("short") if "short" in kv else None
    return _flag_from_arg(name, flags, kv, typ=typ, doc=doc)


def _parse_command_new(s, open_p: int, used: set[int], root: str = "") -> tuple[list[Node], int]:
    """Return commands from this Command::new(...) chain and the end index."""
    close = match_paren(s.code, open_p)
    if close < open_p:
        return [], open_p
    used.add(open_p)
    strs = _strings(s.nc[open_p + 1:close])
    if not strs:
        return [], close + 1
    name = strs[0].split()[0]
    full = f"{root} {name}".strip() if root else name
    doc = ""
    flags: list[Node] = []
    kids: list[Node] = []
    i = close + 1
    while True:
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        if i >= len(s.code) or s.code[i] != ".":
            break
        m = re.match(r"\.(\w+)\s*\(", s.code[i:])
        if not m:
            break
        p = i + m.end() - 1
        e = match_paren(s.code, p)
        if e < p:
            break
        meth = m.group(1)
        inner_code_start = p
        if meth in ("about", "help"):
            strs = _strings(s.nc[p + 1:e])
            if strs:
                doc = strs[0]
        elif meth == "arg":
            am = _ARG_NEW.search(s.code, p, e + 1)
            if am:
                f = _parse_arg_new(s, am.end() - 1)
                if f:
                    flags.append(f)
        elif meth == "subcommand":
            cm = _CMD_NEW.search(s.code, p, e + 1)
            if cm:
                sub, _ = _parse_command_new(s, cm.end() - 1, used, root=full)
                kids.extend(sub)
        i = e + 1
        _ = inner_code_start
    seen: set[str] = set()
    uniq = []
    for f in flags:
        if f.name not in seen:
            seen.add(f.name)
            uniq.append(f)
    return [Node(Kind.COMMAND, full, doc=doc, children=tuple(uniq)), *kids], i


def _builder_commands(s) -> list[Node]:
    used: set[int] = set()
    out: list[Node] = []
    for m in _CMD_NEW.finditer(s.code):
        open_p = m.end() - 1
        if open_p in used:
            continue
        nodes, _ = _parse_command_new(s, open_p, used)
        out.extend(nodes)
    return out
