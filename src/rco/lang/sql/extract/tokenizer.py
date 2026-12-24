"""SQL tokenizer and token rendering for the SQL schema extractor (split from lang/sql/extract.py, card 1619)."""
from __future__ import annotations

import re
from dataclasses import dataclass


class _ParseError(Exception):
    pass


@dataclass(slots=True)
class _Tok:
    kind: str           # "w" word, "q" quoted name, "s" string, "n" number, "p" punct, "sep"
    text: str
    line: int           # internal only; never reaches a Node
    lead: str = ""      # first line of the -- block right above this token
    trail: str = ""     # -- comment that ends this token's line
    end_line: int = 0


_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
_NUM = re.compile(r"0[xX][0-9A-Fa-f]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_DELIM = re.compile(r"[ \t]*DELIMITER[ \t]+(\S+)[^\n]*", re.IGNORECASE)
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_PUNCT2 = ("::", "<=", ">=", "<>", "!=", "||", "->>", "->", ":=")


def _comment_text(raw: str) -> str:
    return raw.lstrip("-").strip()


def _tokenize(text: str) -> list[_Tok]:
    toks: list[_Tok] = []
    pending: list[str] = []         # -- lines since the last token, blank line resets
    delim = ";"
    i, n, line = 0, len(text), 1
    at_line_start = True
    depth = 0          # parenthesis depth: DELIMITER is a directive only at depth 0

    def add(kind: str, s: str, start_line: int) -> None:
        nonlocal pending
        lead = next((p for p in pending if p), "")
        toks.append(_Tok(kind, s, start_line, lead=lead, end_line=line))
        pending = []

    while i < n:
        c = text[i]
        if at_line_start and depth == 0 and (not toks or toks[-1].kind == "sep"):
            m = _DELIM.match(text, i)
            if m:
                delim = m.group(1)
                add("sep", delim, line)
                i = m.end()
                continue
        if c == "\n":
            # a blank line ends a comment block
            j = text.rfind("\n", 0, i)
            if text[j + 1:i].strip() == "":
                pending = []
            line += 1
            i += 1
            at_line_start = True
            continue
        if c in " \t\r\f\v":
            i += 1
            continue
        at_line_start = False
        if delim != ";" and text.startswith(delim, i):
            add("sep", delim, line)
            i += len(delim)
            continue
        if text.startswith("--", i) or c == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            body = _comment_text(text[i:j]) if c == "-" else ""
            if toks and toks[-1].end_line == line:
                if c == "-" and not toks[-1].trail:
                    toks[-1].trail = body
            elif c == "-":
                pending.append(body)
            i = j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise _ParseError("unterminated block comment")
            line += text.count("\n", i, j)
            i = j + 2
            continue
        start = line
        if c in "'\"`":
            j = i + 1
            while True:
                if j >= n:
                    raise _ParseError("unterminated literal")
                ch = text[j]
                if ch == "\\" and c == "'":
                    j += 2
                    continue
                if ch == c:
                    if j + 1 < n and text[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            raw = text[i:j + 1]
            line += raw.count("\n")
            add("s" if c == "'" else "q", raw, start)
            i = j + 1
            continue
        if c == "$":
            m = _DOLLAR.match(text, i)
            if m:
                j = text.find(m.group(0), m.end())
                if j < 0:
                    raise _ParseError("unterminated dollar string")
                raw = text[i:j + len(m.group(0))]
                line += raw.count("\n")
                add("s", raw, start)
                i += len(raw)
                continue
        m = _WORD.match(text, i)
        if m:
            add("w", m.group(0), start)
            i = m.end()
            continue
        m = _NUM.match(text, i)
        if m and m.group(0):
            add("n", m.group(0), start)
            i = m.end()
            continue
        if c == ";":
            add("sep", ";", start)
            i += 1
            continue
        p2 = next((p for p in _PUNCT2 if text.startswith(p, i)), None)
        p = p2 or c
        if p == "(":
            depth += 1
        elif p == ")":
            depth = max(0, depth - 1)
        add("p", p, start)
        i += len(p)
    return toks


# --- rendering ------------------------------------------------------------

_TIGHT_BEFORE = {",", ")", ".", "::", "@", "[", "]"}
_TIGHT_AFTER = {"(", ",", ".", "::", "@", "["}

# Grammatical keywords, types and functions that stay upper-case inside
# CHECK. Identifiers (including reserved words used as column names such
# as user, value, name, key, type, date, id) are lower-cased.
_CHECK_KEYWORDS = frozenset({
    "AND", "OR", "NOT", "IN", "IS", "NULL", "LIKE", "ILIKE", "BETWEEN",
    "EXISTS", "CASE", "WHEN", "THEN", "ELSE", "END", "TRUE", "FALSE",
    "DISTINCT", "UNIQUE", "ANY", "ALL", "SOME", "ESCAPE", "COLLATE",
    "SIMILAR", "TO", "FROM", "AS", "CAST", "COALESCE", "NULLIF",
    "GREATEST", "LEAST", "EXTRACT", "INTERVAL", "CURRENT_DATE",
    "CURRENT_TIME", "CURRENT_TIMESTAMP", "LOCALTIME", "LOCALTIMESTAMP",
    "DEFAULT", "NEW", "OLD", "MATCH", "AGAINST", "REGEXP", "RLIKE",
    "SOUNDS", "DIV", "MOD", "XOR", "ISNULL", "IF", "IFNULL", "CONCAT",
    "SUBSTRING", "SUBSTR", "TRIM", "CHAR", "CHARACTER", "BINARY",
    "UNSIGNED", "SIGNED", "INTEGER", "INT", "BIGINT", "SMALLINT",
    "TINYINT", "DECIMAL", "NUMERIC", "FLOAT", "DOUBLE", "REAL",
    "BOOLEAN", "BOOL", "TEXT", "TIMESTAMP", "TIMESTAMPTZ", "VARCHAR",
    "NVARCHAR", "CLOB", "BLOB", "JSON", "JSONB", "UUID", "ARRAY", "ROW",
    "YEAR", "MONTH", "DAY", "HOUR", "MINUTE", "SECOND", "ZONE", "AT",
    "WITHOUT", "WITH", "PRECISION", "ASC", "DESC", "USING", "OVERLAPS",
    "UNKNOWN", "SYMMETRIC", "ASYMMETRIC", "ONLY", "BOTH", "LEADING",
    "TRAILING", "FOR", "OF", "BY", "ON", "LOWER", "UPPER", "LENGTH",
    "LEN", "ABS", "MIN", "MAX", "AVG", "SUM", "COUNT", "ROUND", "FLOOR",
    "CEIL", "CEILING", "POWER", "SQRT", "POSITION", "OVERLAY", "NOW",
    "DATE_TRUNC", "DATE_PART", "AGE", "CURRENT_USER", "SESSION_USER",
})


def _render(toks: list[_Tok], *, check_idents: bool = False) -> str:
    out: list[str] = []
    prev: _Tok | None = None
    unary = False       # the previous token was a sign with no operand before it
    check_depth = 0     # paren depth inside a CHECK clause, when check_idents
    await_check = False
    for t in toks:
        in_check = check_depth > 0
        if t.kind == "w":
            if check_idents and in_check and t.text.upper() not in _CHECK_KEYWORDS:
                s = t.text.lower()
            else:
                s = t.text.upper()
        else:
            s = t.text
        if prev is not None:
            tight = unary or (t.text in _TIGHT_BEFORE and t.kind == "p") or (
                prev.text in _TIGHT_AFTER and prev.kind == "p") or (
                t.text == "(" and t.kind == "p" and prev.kind in ("w", "q"))
            if not tight:
                out.append(" ")
        out.append(s)
        unary = t.kind == "p" and t.text in ("-", "+") and (
            prev is None or (prev.kind == "p" and prev.text != ")")
            or _is_w(prev, "DEFAULT", "AND", "OR", "NOT", "THEN", "ELSE", "WHEN"))
        if check_idents:
            if _is_w(t, "CHECK"):
                await_check = True
            elif await_check and _is_p(t, "("):
                check_depth = 1
                await_check = False
            elif check_depth:
                if _is_p(t, "("):
                    check_depth += 1
                elif _is_p(t, ")"):
                    check_depth -= 1
            else:
                await_check = False
        prev = t
    return "".join(out)

def _ident(t: _Tok) -> str:
    if t.kind == "q":
        q = t.text[0]
        return t.text[1:-1].replace(q + q, q)
    return t.text.lower()


def _unquote(t: _Tok) -> str:
    body = t.text[1:-1].replace("''", "'")
    return body.replace("\\'", "'")


def _first_line(s: str) -> str:
    return next((ln.strip() for ln in s.splitlines() if ln.strip()), "")


def _is_w(t: _Tok | None, *words: str) -> bool:
    return t is not None and t.kind == "w" and t.text.upper() in words


def _is_p(t: _Tok | None, p: str) -> bool:
    return t is not None and t.kind == "p" and t.text == p
