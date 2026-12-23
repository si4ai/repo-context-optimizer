"""CLI commands and flags for Symfony Console and Laravel Artisan commands (tree-contract section 6).

Read from one file, nothing compiled or run. A class is a COMMAND when it names itself with
`#[AsCommand(name: 'app:serve', description: '...')]`, `$defaultName = 'app:serve'`,
`->setName('app:serve')`, or a Laravel `$signature = 'app:serve {src} {--p|port=}'`. Its
`->addOption('port', 'p', ..., 'help')` and `->addArgument('src', ..., 'help')` calls, and the
`{arg}` and `{--option}` words of a signature, are FLAG children (`--port` with short
`-p`; an argument by its name). A class that names no command gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.cmdtext import split_commas, strings, unique
from rco.lang.engine import find_open, match_brace, match_paren, scan

_CLASS = re.compile(r"\bclass\s+(\w+)")
_AS = re.compile(r"#\[\s*(?:\\?\w+\\)*AsCommand\s*\(")
_NAME_ARG = re.compile(r"\bname\s*:\s*['\"]([^'\"]+)['\"]")
_DESC_ARG = re.compile(r"\bdescription\s*:\s*['\"]([^'\"]*)['\"]")
_DEFAULT = re.compile(r"\$defaultName\s*=\s*['\"]([^'\"]+)['\"]")
_DEFAULT_DESC = re.compile(r"\$(?:defaultDescription|description)\s*=\s*['\"]([^'\"]*)['\"]")
_SIGNATURE = re.compile(r"\$signature\s*=\s*(?:'((?:\\.|[^'\\])*)'|\"((?:\\.|[^\"\\])*)\")")
_CALL = re.compile(r"->\s*(setName|setDescription|addOption|addArgument)\s*\(")
_WORD = re.compile(r"\{\s*(--)?([^}\s:]+)\s*(?::\s*([^}]*))?\}")


def _signature(sig: str) -> tuple[str, list[Node]]:
    name, _, rest = sig.strip().partition(" ")
    flags: list[Node] = []
    for m in _WORD.finditer(rest):
        word, doc = m.group(2), (m.group(3) or "").strip()
        word = word.split("=", 1)[0].rstrip("?*")
        if m.group(1):
            short, _, long = word.rpartition("|")
            attrs = (("short", "-" + short),) if short else ()
            flags.append(Node(Kind.FLAG, "--" + long, doc=doc, attrs=attrs))
        elif word:
            flags.append(Node(Kind.FLAG, word, doc=doc))
    return name, flags


def _class_node(s, text_before: str, body_lo: int, body_hi: int) -> Node | None:
    """The COMMAND a class declares (text_before: the code since the previous class), else None."""
    name, doc = "", ""
    flags: list[Node] = []
    am = _AS.search(text_before)
    if am:
        attr = text_before[am.end():]
        nm, dm = _NAME_ARG.search(attr), _DESC_ARG.search(attr)
        name = nm.group(1) if nm else ""
        doc = dm.group(1) if dm else ""
    body = s.nc[body_lo:body_hi]
    sm = _SIGNATURE.search(body)
    if sm:
        name, flags = _signature(sm.group(1) or sm.group(2) or "")
    dn = _DEFAULT.search(body)
    if dn and not name:
        name = dn.group(1)
    dd = _DEFAULT_DESC.search(body)
    if dd and not doc:
        doc = dd.group(1)
    for m in _CALL.finditer(s.code, body_lo, body_hi):
        close = match_paren(s.code, m.end() - 1)
        parts = split_commas(s.nc[m.end():close]) if close > 0 else []
        got = [strings(p)[0] if strings(p) else "" for p in parts]
        kind = m.group(1)
        if kind == "setName" and got and got[0] and not name:
            name = got[0]
        elif kind == "setDescription" and got and got[0] and not doc:
            doc = got[0]
        elif kind == "addOption" and got and got[0]:
            short = got[1] if len(got) > 1 and got[1] else ""
            attrs = (("short", "-" + short),) if short else ()
            help_ = got[3] if len(got) > 3 else ""
            flags.append(Node(Kind.FLAG, "--" + got[0], doc=help_, attrs=attrs))
        elif kind == "addArgument" and got and got[0]:
            flags.append(Node(Kind.FLAG, got[0], doc=got[2] if len(got) > 2 else ""))
    if not name:
        return None
    return Node(Kind.COMMAND, name, doc=doc, children=tuple(unique(flags)))


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"AsCommand", b"defaultName", b"setName", b"$signature")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), "php")
        out: list[Node] = []
        prev = 0
        for cm in _CLASS.finditer(s.code):
            o = find_open(s.code, cm.end(), stops=";")
            if o < 0:
                continue
            end = match_brace(s.code, o)
            node = _class_node(s, s.nc[prev:cm.start()], o + 1, end)
            if node:
                out.append(node)
            prev = end
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in unique(out)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class PhpCliExtractor:
    name: ClassVar[str] = "phpcli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".php")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
