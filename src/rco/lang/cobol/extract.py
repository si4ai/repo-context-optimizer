"""COBOL Tree: programs, paragraphs, ENTRY points and data items, in fixed or free format (rules in rco.lang.cobol)."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import _container
from rco.lang.engine import Scan, doc_before as _doc_before, norm

# registry suffixes are exact, so each case spelling (.cbl, .CBL, .Cbl) is listed
COBOL_EXT = tuple(e for x in (".cob", ".cbl", ".cobol", ".cpy", ".copy") for e in (x, x.upper(), "." + x[1:].capitalize()))
COPYBOOK_EXT = (".cpy", ".copy", ".CPY", ".COPY")

_DIRECTIVE = re.compile(r"(?:>>\s*SOURCE\s+(?:FORMAT\s+)?(?:IS\s+)?|\$\s*SET\s+SOURCEFORMAT\s*[(\"']*\s*)"
                        r"(?P<f>FREE|FIXED|VARIABLE)", re.I)
_INDICATORS = frozenset(" *-/DdC$\t")
_WORD = r"[A-Za-z0-9][A-Za-z0-9_-]*"
_PROGRAM_ID = re.compile(rf"\bPROGRAM-ID\s*\.?\s*(?P<q>[\"']?)(?P<n>{_WORD})(?P=q)", re.I)
_END_PROGRAM = re.compile(rf"\bEND\s+PROGRAM\s+[\"']?{_WORD}[\"']?\s*\.", re.I)
_DIVISION = re.compile(r"\b(?P<d>IDENTIFICATION|ID|ENVIRONMENT|DATA|PROCEDURE)\s+DIVISION\b", re.I)
_SECTION = re.compile(rf"(?P<n>{_WORD})\s+SECTION(?:\s+\d+)?\s*$", re.I)
_PROC_DIV = re.compile(r"\bPROCEDURE\s+DIVISION\b(?P<rest>[^.]*)", re.I)
_ENTRY = re.compile(rf"\bENTRY\s+(?P<q>[\"'])(?P<n>{_WORD})(?P=q)(?P<rest>[^.]*)", re.I)
_PIC = re.compile(r"\bPIC(?:TURE)?\s+(?:IS\s+)?(?P<p>\S+)", re.I)
_OCCURS = re.compile(r"\bOCCURS\s+(?P<n>\d+(?:\s+TO\s+\d+)?)", re.I)
_ENTRY_LINE = re.compile(rf"^(?P<lvl>\d{{1,2}})(?:\s+(?P<n>{_WORD}))?(?P<rest>.*)$", re.S)
_SENTENCE_END = re.compile(r"\.(?=\s|$)")
# single-word statements and scope ends that end with a period like a paragraph name does
_NOT_PARAGRAPH = frozenset(("EXIT", "GOBACK", "CONTINUE", "DECLARATIVES", "ELSE", "STOP", "END", "SKIP1",
                            "SKIP2", "SKIP3", "EJECT", "COPY", "REPLACE", "EXEC", "ENTRY"))
_PUBLIC_SECTIONS = ("linkage",)


def _fixed_votes(lines: list[str]) -> bool:
    """Fixed unless more than a tenth of the code lines put a non-indicator in column 7."""
    code = bad = 0
    for ln in lines:
        if not ln.strip() or _DIRECTIVE.search(ln) or len(ln.rstrip()) <= 6 and not ln.lstrip().startswith("*>"):
            continue  # a sequence number alone says nothing
        code += 1
        first = len(ln) - len(ln.lstrip())
        if ln.lstrip().startswith("*>") and first < 6:
            bad += 1
        elif len(ln) > 6 and ln[6] not in _INDICATORS:
            bad += 1
    return bad * 10 <= code


def _strings(line: str, lo: int, hi: int, out_nc: list[str], out_code: list[str], base: int) -> int | None:
    """Mask '...' and "..." in line[lo:hi] (code keeps the quotes only); return the offset of a `*>` comment."""
    i = lo
    while i < hi:
        ch = line[i]
        if ch in "\"'":
            j = line.find(ch, i + 1, hi)
            while j >= 0 and j + 1 < hi and line[j + 1] == ch:  # a doubled quote inside
                j = line.find(ch, j + 2, hi)
            end = hi - 1 if j < 0 else j
            for k in range(i + 1, end + (j < 0)):
                out_code[base + k] = " "
            i = end + 1
            continue
        if ch == "*" and i + 1 < hi and line[i + 1] == ">":
            return i
        i += 1
    return None


def source(text: str) -> tuple[str, Scan]:
    """(format, Scan) with the sequence area, columns 73 on and comments blanked, offsets kept."""
    lines = text.split("\n")
    fmt = "fixed" if _fixed_votes(lines) else "free"
    first = fmt
    norm_t = list(text)
    nc = list(text)
    code = list(text)
    comments: list[tuple[int, int]] = []
    pos = 0
    for ln in lines:
        n = len(ln.rstrip("\r"))
        d = _DIRECTIVE.search(ln)
        if d:
            fmt = "free" if d.group("f").upper() == "FREE" else "fixed"
            for k in range(pos, pos + n):
                nc[k] = code[k] = " "
            pos += len(ln) + 1
            continue
        lo, hi = 0, n
        if fmt == "fixed":
            hi = min(n, 72)
            for k in list(range(pos, pos + min(n, 6))) + list(range(pos + hi, pos + n)):
                norm_t[k] = nc[k] = code[k] = " "
            lo = 7
            ind = ln[6] if n > 6 else " "
            if n > 6:
                norm_t[pos + 6] = ind if ind in "*/" else " "
                nc[pos + 6] = code[pos + 6] = " "
            if ind in "*/":
                body_end = pos + len(ln[:hi].rstrip())
                if body_end > pos + 6:
                    comments.append((pos + 6, body_end))
                for k in range(pos, pos + n):
                    nc[k] = code[k] = " "
                pos += len(ln) + 1
                continue
        at = _strings(ln, lo, hi, nc, code, pos) if hi > lo else None
        if at is not None:
            end = pos + len(ln[:hi].rstrip())
            comments.append((pos + at, end))
            for k in range(pos + at, pos + n):
                nc[k] = code[k] = " "
        pos += len(ln) + 1
    t = "".join(norm_t)
    return first, Scan(t, "".join(nc), "".join(code), tuple(comments), (0,) * len(t))


def _sentences(code: str, lo: int, hi: int):
    """(start, end) of each period-ended sentence in code[lo:hi], start at its first non-space."""
    i = lo
    for m in _SENTENCE_END.finditer(code, lo, hi):
        j = i
        while j < m.start() and code[j].isspace():
            j += 1
        if j < m.start():
            yield j, m.start()
        i = m.end()


def doc_before(s: Scan, at: int) -> str:
    """The comment line above a unit; a trailing comment on the previous line is that line's."""
    for a, b in reversed(s.comments):
        if b <= at:
            if s.text[s.text.rfind("\n", 0, a) + 1:a].strip(" \t0123456789") and s.text[b:at].count("\n") <= 1:
                return ""
            break
    return _doc_before(s, at).lstrip("> ")


def _args(rest: str) -> str:
    rest = norm(rest)
    return f"({rest})" if rest else ""


def _col(text: str, at: int) -> int:
    return at - (text.rfind("\n", 0, at) + 1)


def _data(s: Scan, lo: int, hi: int, section: str, out: list[Node]) -> None:
    """Level 01 and 77 items of code[lo:hi] as fields with their PIC; a group has no PIC and says so."""
    items: list[tuple[int, int, str, str]] = []  # (level, start, name, sig)
    for a, b in _sentences(s.code, lo, hi):
        m = _ENTRY_LINE.match(s.code[a:b])
        if not m or not m.group("n"):
            continue
        lvl = int(m.group("lvl"))
        if lvl > 49 and lvl != 77:
            continue
        name = s.nc[a + m.start("n"):a + m.end("n")]
        if name.upper() == "FILLER":
            continue
        rest = s.nc[a + m.end("n"):b]
        sig = []
        if p := _PIC.search(rest):
            sig.append("PIC " + p.group("p"))
        if o := _OCCURS.search(rest):
            sig.append("OCCURS " + norm(o.group("n")))
        items.append((lvl, a, name, " ".join(sig)))
    attrs = (("section", section),) if section else ()
    for k, (lvl, a, name, sig) in enumerate(items):
        if lvl not in (1, 77):
            continue
        group = lvl == 1 and k + 1 < len(items) and items[k + 1][0] not in (1, 77)
        out.append(Node(Kind.FIELD, name, sig=sig, doc=doc_before(s, a),
                        attrs=tuple(sorted(attrs + ((("group", "1"),) if group else ())))))


def _paragraphs(s: Scan, lo: int, hi: int, fixed: bool, out: list[Node]) -> None:
    """Sections and paragraphs: a sentence that is only a name (or `name SECTION`) after a sentence end."""
    for a, b in _sentences(s.code, lo, hi):
        sent = s.code[a:b]
        if "\n" in sent.strip():
            continue
        col = _col(s.code, a)
        if fixed and not 7 <= col <= 10:
            continue
        sec = _SECTION.match(sent)
        word = sec.group("n") if sec else sent.strip()
        if not re.fullmatch(_WORD, word) or not re.search(r"[A-Za-z]", word) or word.upper() in _NOT_PARAGRAPH \
                or word.upper().startswith("END-"):
            continue
        name = s.nc[a:a + len(word)]
        attrs = (("kind", "section"),) if sec else ()
        out.append(Node(Kind.PROCEDURE, name, doc=doc_before(s, a), attrs=attrs))


def _section_spans(s: Scan, lo: int, hi: int) -> list[tuple[str, int, int]]:
    """(section name lower-case, start, end) of the DATA DIVISION sections in [lo, hi)."""
    marks = [(m.group(1).lower(), m.start(), m.end())
             for m in re.finditer(r"\b((?:WORKING|LOCAL)-STORAGE|LINKAGE|FILE|SCREEN|REPORT|COMMUNICATION)\s+SECTION\s*\.",
                                  s.code[:hi], re.I) if m.start() >= lo]
    return [(name, end, marks[k + 1][1] if k + 1 < len(marks) else hi) for k, (name, _, end) in enumerate(marks)]


def _program(s: Scan, lo: int, hi: int, name: str, fixed: bool) -> Node:
    divs = {m.group("d").upper(): m.start() for m in _DIVISION.finditer(s.code, lo, hi)}
    kids: list[Node] = []
    proc = divs.get("PROCEDURE", hi)
    data = divs.get("DATA")
    if data is not None:
        for sec, a, b in _section_spans(s, data, proc):
            _data(s, a, b, sec, kids)
    sig = ""
    if "PROCEDURE" in divs:
        pm = _PROC_DIV.match(s.code, proc)
        if pm:
            sig = norm(s.nc[pm.start("rest"):pm.end("rest")])
            body = pm.end() + 1
            _paragraphs(s, body, hi, fixed, kids)
            for e in _ENTRY.finditer(s.nc, body, hi):
                if s.code[e.start()] == s.nc[e.start()]:
                    kids.append(Node(Kind.PROCEDURE, e.group("n"), sig=_args(e.group("rest")),
                                     doc=doc_before(s, e.start()), attrs=(("entry", "1"),)))
    seen: set[tuple[str, str, str]] = set()
    uniq = []
    for k in kids:
        key = (k.kind.value, k.name.upper(), k.sig)
        if key not in seen:
            seen.add(key)
            uniq.append(k)
    head = s.text.rfind("\n", 0, divs.get("IDENTIFICATION", divs.get("ID", lo))) + 1
    return Node(Kind.CLASS, name, sig=sig, doc=doc_before(s, head + _indent(s.text, head)),
                attrs=(("kind", "program"),), children=tuple(uniq))


def _indent(text: str, at: int) -> int:
    end = text.find("\n", at)
    line = text[at:] if end < 0 else text[at:end]
    return len(line) - len(line.lstrip())


def _names(s: Scan) -> list[tuple[int, str]]:
    """PROGRAM-ID names from nc (a quoted name is masked in code)."""
    out = []
    for m in _PROGRAM_ID.finditer(s.nc):
        if s.code[m.start()] in "Pp":
            out.append((m.start(), m.group("n")))
    return out


class CobolExtractor:
    name: ClassVar[str] = "cobol"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(COBOL_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        fmt, s = source(src.text())
        fixed = fmt == "fixed"
        out: list[Node] = []
        progs = _names(s)
        if progs:
            ends = [m.end() for m in _END_PROGRAM.finditer(s.code)]
            for k, (at, name) in enumerate(progs):
                lo = s.code.rfind("\n", 0, at) + 1
                # a nested program ends its parent's procedure division
                hi = progs[k + 1][0] if k + 1 < len(progs) else len(s.code)
                ident = list(re.finditer(r"\b(?:IDENTIFICATION|ID)\s+DIVISION\b", s.code[:at], re.I))
                if ident and ident[-1].start() >= (progs[k - 1][0] if k else 0):
                    lo = ident[-1].start()
                if k + 1 < len(progs):
                    nxt = list(re.finditer(r"\b(?:IDENTIFICATION|ID)\s+DIVISION\b", s.code[:progs[k + 1][0]], re.I))
                    if nxt and nxt[-1].start() > at:
                        hi = nxt[-1].start()
                for e in ends:
                    if at < e <= hi:
                        hi = e
                        break
                out.append(_program(s, lo, hi, name, fixed))
        else:
            _data(s, 0, len(s.code), "", out)
            _paragraphs(s, 0, len(s.code), fixed, out)
        return _container(src, "cobol", s, out, [("format", fmt)])
