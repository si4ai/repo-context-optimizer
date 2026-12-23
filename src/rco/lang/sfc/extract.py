"""Code contract for Vue, Svelte and Astro components (rules in rco.lang.sfc; rco.lang.common has the shape)."""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import _container, _merge, _text
from rco.lang.engine import Scan, doc_before, header_doc, match_brace, match_paren, scan
from rco.lang.js.extract import ID, _js_scope
from rco.lang.sfc.blocks import SFC_EXT, script_part

_LANG = {".vue": "vue", ".svelte": "svelte", ".astro": "astro"}

_DEFINE = re.compile(r"\b(?P<fn>defineProps|defineEmits|\$props|createEventDispatcher)\s*(?P<open>[<(])")
_OPTION = re.compile(r"(?:^|[\s,{])(?P<key>props|emits)\s*:\s*(?P<open>[\[{])")
_EXPORT_LET = re.compile(rf"\bexport\s+(?:let|var)\s+(?P<name>{ID})")
_DESTRUCT = re.compile(r"\b(?:let|const|var)\s*(?P<open>\{)")
_ASSIGNED = re.compile(r"\}\s*(?::\s*(?P<type>[\w$.]+)\s*)?=\s*(?P<src>\$props\s*\(|Astro\.props\b)")
_PROPS_TYPE = re.compile(r"\b(?:interface\s+Props\b[^{]*|type\s+Props\s*=\s*)(?P<open>\{)")
_DISPATCH = re.compile(r"\bdispatch\s*\(\s*(?P<q>[\"'])(?P<name>[^\"'\n]+)(?P=q)")
_KEY = re.compile(rf"(?P<q>[\"']?)(?P<name>{ID}(?::{ID})?|[\w$:-]+)(?P=q)\s*(?P<opt>\?)?\s*(?P<sep>[:(=,}}]|$)")
_CALL_EVENT = re.compile(r"\(\s*\w+\s*:\s*(?P<q>[\"'])(?P<name>[^\"'\n]+)(?P=q)")


def _top_parts(s: Scan, o: int, close: int) -> list[tuple[int, int]]:
    """Spans of the comma or semicolon separated items directly inside the bracket at o."""
    parts, a, d = [], o + 1, 0
    for j in range(o + 1, close):
        c = s.code[j]
        if c in "([{<":
            d += 1
        elif c in ")]}>" and not (c == ">" and s.code[j - 1] == "="):
            d -= 1
        elif d == 0 and c in ",;\n":
            parts.append((a, j))
            a = j + 1
    parts.append((a, close))
    return [(x, y) for x, y in parts if s.nc[x:y].strip()]


def _close(s: Scan, o: int) -> int:
    ch = s.code[o]
    if ch == "{":
        return match_brace(s.code, o)
    pair = {"(": ")", "[": "]", "<": ">"}[ch]
    return match_paren(s.code, o, ch, pair)


def _keys(s: Scan, o: int) -> list[tuple[str, str, str]]:
    """(name, type, doc) of each member of the object, array or type literal at o."""
    close = _close(s, o)
    out: list[tuple[str, str, str]] = []
    for a, b in _top_parts(s, o, close):
        item = s.nc[a:b].strip()
        doc = doc_before(s, a + len(s.nc[a:b]) - len(s.nc[a:b].lstrip()))
        if item.startswith("..."):
            continue
        if s.code[o] == "[":
            m = re.fullmatch(r"([\"'])(.+)\1", item)
            if m:
                out.append((m.group(2), "", doc))
            continue
        m = _CALL_EVENT.match(item)  # defineEmits<{ (e: 'change', id: number): void }>
        if m:
            out.append((m.group("name"), "", doc))
            continue
        m = _KEY.match(item)
        if not m:
            continue
        typ = ""
        if m.group("sep") == ":":
            typ = re.sub(r"\s+", " ", item[m.end():]).strip()
        out.append((m.group("name"), typ if len(typ) <= 80 else "...", doc))
    return out


def _named_type(s: Scan, name: str) -> int:
    m = re.search(rf"\b(?:interface\s+{re.escape(name)}\b[^{{=;]*|type\s+{re.escape(name)}\s*=\s*)\{{", s.code)
    return m.end() - 1 if m else -1


def _type_or_literal(s: Scan, o: int) -> int:
    """At a `<`: the `{` of an inline type literal, or of a local interface or type it names."""
    inner = s.code[o + 1:_close(s, o)].strip()
    if inner.startswith("{"):
        return s.code.index("{", o)
    m = re.fullmatch(rf"({ID})", inner)
    return _named_type(s, m.group(1)) if m else -1


def _props_events(s: Scan) -> tuple[list[tuple[str, tuple[str, str]]], list[str], list[str]]:
    """(props with their type and doc, events, the names props or events come from in another file)."""
    props: list[tuple[str, str, str]] = []
    events: list[str] = []
    elsewhere: list[str] = []
    for m in _DEFINE.finditer(s.code):
        fn, o = m.group("fn"), m.start("open")
        kind = "event" if fn in ("defineEmits", "createEventDispatcher") else "prop"
        if fn == "$props":
            continue  # read from the destructuring it is assigned to
        at = _type_or_literal(s, o) if s.code[o] == "<" else -1
        if at < 0 and s.code[o] == "(":
            k = o + 1 + len(s.code[o + 1:]) - len(s.code[o + 1:].lstrip())
            at = k if k < len(s.code) and s.code[k] in "[{" else -1
        if at < 0:
            inner = s.nc[o + 1:_close(s, o)].strip()
            if re.fullmatch(rf"{ID}(?:\.{ID})*", inner):
                elsewhere.append(f"{'emits' if kind == 'event' else 'props'} {inner}")
        if at >= 0:
            got = _keys(s, at)
            if kind == "prop":
                props += got
            else:
                events += [n for n, _, _ in got]
    for m in _OPTION.finditer(s.code):
        got = _keys(s, m.start("open"))
        if m.group("key") == "props":
            props += [(n, "", d) for n, _, d in got]
        else:
            events += [n for n, _, _ in got]
    props += [(m.group("name"), "", doc_before(s, m.start())) for m in _EXPORT_LET.finditer(s.code)]
    for m in _DESTRUCT.finditer(s.code):
        o = m.start("open")
        close = match_brace(s.code, o)
        a = _ASSIGNED.match(s.code, close)
        if not a:
            continue
        typed = {}
        if a.group("type"):
            t = _named_type(s, a.group("type"))
            typed = {n: (ty, d) for n, ty, d in _keys(s, t)} if t >= 0 else {}
            if t < 0:
                elsewhere.append(f"props {a.group('type')}")
        for x, y in _top_parts(s, o, close):
            km = re.match(rf"\s*({ID})", s.nc[x:y])
            if km and not s.nc[x:y].strip().startswith("..."):
                props.append((km.group(1), *typed.get(km.group(1), ("", ""))))
    for m in _PROPS_TYPE.finditer(s.code):
        props += _keys(s, m.start("open"))
    events += [m.group("name") for m in _DISPATCH.finditer(s.nc)
               if s.code[m.start("name")] == " "]
    seen: dict[str, tuple[str, str]] = {}
    for n, t, d in props:
        old = seen.get(n, ("", ""))
        seen[n] = (t or old[0], d or old[1])
    return sorted(seen.items()), sorted(set(events)), list(dict.fromkeys(elsewhere))


class SfcExtractor:
    name: ClassVar[str] = "sfc"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(SFC_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        lang = _LANG[PurePosixPath(src.path).suffix]
        part, ts = script_part(src.path, text)
        s = scan(part, "js")
        nodes: list[Node] = []
        exports: set[str] = set()
        _js_scope(s, 0, len(s.code), 0, True, ts, exports, nodes, iife_ok=False)
        props, events, elsewhere = _props_events(s)
        if props or events or elsewhere:
            kids = [Node(Kind.FIELD, n, sig=t, doc=d, attrs=(("role", "prop"),)) for n, (t, d) in props]
            kids += [Node(Kind.FIELD, n, sig="event", attrs=(("role", "event"),)) for n in events]
            nodes.append(Node(Kind.CLASS, PurePosixPath(src.path).stem, sig=", ".join(elsewhere),
                              doc=header_doc(s), attrs=(("kind", "component"),),
                              children=tuple(kids)))
        if exports:
            nodes.append(Node(Kind.EXPORT, "exports", sig=json.dumps(sorted(exports))))
        attrs = [("module", "esm")] + ([("script", "ts")] if ts else [])
        return _container(src, lang, s, _merge(nodes), attrs)
