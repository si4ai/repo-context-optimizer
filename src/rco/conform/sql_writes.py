"""SQL write detection shared by the code adapters: writes to declared state stores.

a write is INSERT, REPLACE, UPDATE or DELETE on a declared store (table), with or
without LOW_PRIORITY, DELAYED, HIGH_PRIORITY, QUICK or IGNORE, INSERT without INTO,
an UPDATE whose JOIN list names the store after the first table, and a multi-table
DELETE. comments are blanked first; the inside of string literals is blanked before
clause edges are read, so a comma, WHERE or ; in a literal is not a clause edge.
a store may name columns, store.column, to count only UPDATE assignments to that
column; INSERT, REPLACE and DELETE always count. SQL assembled at run time from
variables is not read.
"""
from __future__ import annotations

import re

_MODS = r"(?:(?:LOW_PRIORITY|DELAYED|HIGH_PRIORITY|QUICK|IGNORE)\s+)*"
_KW = re.compile(r"\b(INSERT|REPLACE|UPDATE|DELETE)\b", re.I)
_NOT_ALIAS = frozenset(
    "JOIN INNER LEFT RIGHT CROSS NATURAL STRAIGHT_JOIN OUTER ON USING SET WHERE ORDER LIMIT AS FORCE USE IGNORE".split()
)
_STRING = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"", re.S)
ROUTINE = re.compile(r"\bCREATE\s+(?:DEFINER\s*=\s*\S+\s+)?(?:PROCEDURE|FUNCTION|TRIGGER)\s+`?(\w+)`?", re.I)


def blank_comments(text: str) -> str:
    """-- , # and /* */ comments become spaces, so offsets and line numbers stay true."""
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "'\"":
            m = _STRING.match(text, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
        if text.startswith("--", i) or ch == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(spaces_text(text[i:j]))
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def spaces_text(s: str) -> str:
    return re.sub(r"[^\n]", " ", s)


def blank_strings(text: str) -> str:
    return _STRING.sub(lambda m: m.group(0)[0] + spaces_text(m.group(0)[1:-1]) + m.group(0)[-1], text)


def _blank_parens(text: str) -> str:
    out, depth = [], 0
    for ch in text:
        if ch == "(":
            depth += 1
            out.append(" " if depth > 1 else ch)
        elif ch == ")":
            out.append(" " if depth > 1 else ch)
            depth = max(0, depth - 1)
        else:
            out.append(ch if depth == 0 or ch == "\n" else " ")
    return "".join(out)


def _names_for(refs: str, table: str) -> set[str]:
    names: set[str] = set()
    for m in re.finditer(rf"(?<![\w.`])`?{re.escape(table)}`?(?![\w.`(])(?:\s+(?:AS\s+)?`?(\w+)`?)?", refs, re.I):
        names.add(table.lower())
        alias = m.group(1)
        if alias and alias.upper() not in _NOT_ALIAS:
            names.add(alias.lower())
    return names


def _clause_end(text: str) -> str:
    return re.split(r"\b(?:WHERE|ORDER\s+BY|LIMIT)\b", text, maxsplit=1, flags=re.I)[0]


def _update_writes(tail: str, table: str, columns: frozenset[str] | None) -> bool:
    tail = blank_strings(tail)
    m = re.match(rf"UPDATE\s+{_MODS}(.*?)\bSET\b(.*)", tail, re.I | re.S)
    if not m:
        return False
    names = _names_for(m.group(1), table)
    if not names:
        return False
    for part in _blank_parens(_clause_end(m.group(2))).split(","):
        lhs = part.split("=", 1)[0].strip().replace("`", "")
        if "=" not in part or not lhs:
            continue
        owner = lhs.rsplit(".", 1)[0].lower() if "." in lhs else ""
        if columns is not None and lhs.rsplit(".", 1)[-1].lower() not in columns:
            continue
        if owner == "" or owner in names:
            return True
    return False


def _delete_writes(tail: str, table: str) -> bool:
    m = re.match(rf"DELETE\s+{_MODS}(.*)", tail, re.I | re.S)
    if not m:
        return False
    rest = _clause_end(m.group(1))
    if re.match(r"FROM\b", rest, re.I):
        after = rest[4:]
        using = re.split(r"\bUSING\b", after, maxsplit=1, flags=re.I)
        if len(using) == 1:
            return bool(_names_for(after, table))
        targets, refs = using
    else:
        parts = re.split(r"\bFROM\b", rest, maxsplit=1, flags=re.I)
        if len(parts) == 1:
            return False
        targets, refs = parts
    names = _names_for(refs, table)
    wanted = {t.strip().replace("`", "").split(".")[0].lower() for t in targets.split(",") if t.strip()}
    return bool(names & wanted)


def split_stores(stores: tuple[str, ...]) -> dict[str, frozenset[str] | None]:
    """table -> protected columns (None: every column)."""
    out: dict[str, set[str] | None] = {}
    for s in stores:
        table, _, column = s.partition(".")
        table = table.strip().lower()
        if not table:
            continue
        if not column:
            out[table] = None
        elif out.get(table, set()) is not None:
            cols = out.setdefault(table, set())
            assert cols is not None
            cols.add(column.strip().lower())
    return {t: (None if c is None else frozenset(c)) for t, c in out.items()}


def sql_writes(text: str, stores: tuple[str, ...]) -> list[int]:
    """offsets of every write to a declared store in one SQL text (comments already allowed)."""
    tables = split_stores(stores)
    if not tables:
        return []
    clean = blank_comments(text)
    plain = blank_strings(clean)
    hits: set[int] = set()
    for m in _KW.finditer(plain):
        kw = m.group(1).upper()
        end = plain.find(";", m.end())
        tail = clean[m.start(): end if end >= 0 else len(clean)]
        for table, columns in tables.items():
            hit = False
            if kw in ("INSERT", "REPLACE"):
                im = re.match(rf"(?:INSERT|REPLACE)\s+{_MODS}(?:INTO\s+)?`?(?:\w+`?\.`?)?(\w+)`?", tail, re.I)
                hit = bool(im and im.group(1).lower() == table)
            elif kw == "UPDATE":
                hit = _update_writes(tail, table, columns)
            elif kw == "DELETE":
                hit = _delete_writes(tail, table)
            if hit:
                hits.add(m.start())
    return sorted(hits)
