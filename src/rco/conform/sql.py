"""SqlAdapter: SQL code extraction for static mapping, bypass scanning and fingerprints.

anchors are the routines a file defines (CREATE PROCEDURE, FUNCTION or TRIGGER) and
the tables it creates. state writes are the writes to declared state stores found by
sql_writes. guards are IF, ELSEIF, WHILE and CASE conditions that name a declared
state, and enum members are the values of an ENUM(...) column whose values overlap
the declared states. the fingerprint hashes the SQL tokens with comments dropped,
whitespace collapsed and keywords and unquoted words lowercased, so formatting,
comment and keyword-case edits do not change it, while a logic edit does. string
literals and quoted identifiers keep their case and content.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from rco.conform.adapters import CodeAnchor
from rco.conform.sql_writes import ROUTINE, blank_comments, sql_writes
from rco.core import reader, textio

CREATE_TABLE = re.compile(r"\bCREATE\s+(?:TEMPORARY\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?(?:\w+`?\.`?)?(\w+)`?", re.I)
TOKEN = re.compile(
    r"'(?:[^'\\]|\\.|'')*'"
    r'|"(?:[^"\\]|\\.|"")*"'
    r"|`(?:[^`]|``)+`"
    r"|[A-Za-z_]\w*"
    r"|\d+(?:\.\d+)?"
    r"|<=>|<>|!=|<=|>=|:=|\|\||&&|<<|>>"
    r"|\S",
    re.S,
)
GUARD = re.compile(r"\b(IF|ELSEIF|WHILE|WHEN)\b(.*?)\b(THEN|DO)\b", re.I | re.S)
ENUM = re.compile(r"\bENUM\s*\(([^)]*)\)", re.I)
LITERAL = re.compile(r"'((?:[^'\\]|\\.|'')*)'|\"((?:[^\"\\]|\\.|\"\")*)\"")
WORD = re.compile(r"[A-Za-z_]\w*")


def read(path: Path) -> str:
    return textio.decode_outside(reader.read_file(path))


def normalize(text: str) -> str:
    """the canonical token stream of SQL text."""
    out = []
    for m in TOKEN.finditer(blank_comments(text)):
        tok = m.group(0)
        out.append(tok if tok[0] in "'\"`" else tok.lower())
    return " ".join(out)


def routine_spans(text: str) -> list[tuple[int, str, int]]:
    """(start offset, routine name, line) of each routine definition."""
    return [(m.start(), m.group(1), text.count("\n", 0, m.start()) + 1) for m in ROUTINE.finditer(text)]


def enclosing(spans: list[tuple[int, str, int]], offset: int) -> str:
    name = "<top>"
    for start, routine, _ in spans:
        if start <= offset:
            name = routine
    return name


class SqlAdapter:
    """CodeAdapter for SQL."""

    language = "sql"

    def anchors(self, path: Path) -> list[CodeAnchor]:
        return self.facts(path, (), ())[0]

    def state_writes(self, path: Path, stores: tuple[str, ...]) -> list[CodeAnchor]:
        return self.facts(path, stores, ())[1]

    def facts(self, path: Path, stores: tuple[str, ...], states: tuple[str, ...], rel: str = "") \
            -> tuple[list[CodeAnchor], list[CodeAnchor], list[tuple[str, str, int]], list[tuple[str, str, int]]]:
        """(anchors, state writes, enum members, guards)."""
        rel = rel or path.name
        text = blank_comments(read(path))
        spans = routine_spans(text)
        anchors = [CodeAnchor(rel, name, line) for _, name, line in spans]
        for m in CREATE_TABLE.finditer(text):
            anchors.append(CodeAnchor(rel, m.group(1), text.count("\n", 0, m.start()) + 1))
        writes = [CodeAnchor(rel, enclosing(spans, off), text.count("\n", 0, off) + 1)
                  for off in sql_writes(text, stores)]
        wanted = {s.lower() for s in states}
        enums: list[tuple[str, str, int]] = []
        for m in ENUM.finditer(text):
            values = [a or b for a, b in LITERAL.findall(m.group(1))]
            if wanted and {v.lower() for v in values} & wanted:
                line = text.count("\n", 0, m.start()) + 1
                enums += [(v, enclosing(spans, m.start()), line) for v in values]
        guards: list[tuple[str, str, int]] = []
        if wanted:
            for m in GUARD.finditer(text):
                words = {w.lower() for w in WORD.findall(m.group(2))}
                hit = sorted(words & wanted)
                if hit:
                    guards.append((hit[0], enclosing(spans, m.start()), text.count("\n", 0, m.start()) + 1))
        return anchors, writes, enums, guards

    def fingerprint(self, path: Path) -> str:
        return hashlib.sha256(textio.encode_outside(normalize(read(path)))).hexdigest()
