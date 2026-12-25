"""Edges of one SQL file: includes, and references to tables, views and routines other SQL files define.

A reference links a SQL file only to a SQL file that defines the named table, view
or routine. A name defined nowhere is not linked. String literals link only when the
whole string is such a name, which is how pgTAP names an object.
"""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.facts import RepoFacts, _norm
from rco.lang.sql.extract.tokenizer import _Tok, _ident, _is_p, _is_w, _tokenize

SQL_EXT = ".sql"
# pgTAP and the usual SQL test layouts: *_test.sql, test_*.sql, and every .sql under tests/
TEST_PATTERNS = ("name:*_test.sql", "name:test_*.sql", "dirci:test", "dirci:tests")

# psql \i / \ir, mysql SOURCE, sqlite .read
_INCLUDE = re.compile(
    r"(?im)^[ \t]*(?:\\i(?:r)?|source|\.read)[ \t]+['\"]?([^\s'\";]+)")
_DEFINE = ("TABLE", "VIEW", "PROCEDURE", "FUNCTION")
_REF = ("FROM", "JOIN", "UPDATE", "INTO", "REFERENCES", "TABLE", "CALL", "TRUNCATE")
_SKIP_CREATE = ("TEMPORARY", "TEMP", "UNIQUE", "OR", "REPLACE", "MATERIALIZED", "RECURSIVE",
                "IF", "NOT", "EXISTS")


def _is_sql(path: str) -> bool:
    return path.lower().endswith(SQL_EXT)


def _name_at(toks: list[_Tok], i: int) -> tuple[str, int] | None:
    """The object name at i, schema qualifier dropped, and the index after it."""
    if i >= len(toks) or toks[i].kind not in ("w", "q"):
        return None
    name = _ident(toks[i])
    j = i + 1
    while j + 1 < len(toks) and _is_p(toks[j], ".") and toks[j + 1].kind in ("w", "q"):
        name = _ident(toks[j + 1])
        j += 2
    return name, j


def defined_names(text: str) -> set[str]:
    """Tables, views, procedures and functions a SQL file creates."""
    try:
        toks = _tokenize(text)
    except Exception:
        return set()
    out: set[str] = set()
    i = 0
    while i < len(toks):
        if _is_w(toks[i], "CREATE"):
            j = i + 1
            while j < len(toks) and toks[j].kind == "w" and toks[j].text.upper() in _SKIP_CREATE:
                j += 1
            if j < len(toks) and _is_w(toks[j], *_DEFINE):
                got = _name_at(toks, j + 1)
                if got:
                    out.add(got[0])
        i += 1
    return out


def referenced_names(text: str) -> set[str]:
    """Object names a SQL file reads or changes, by the keyword before them."""
    try:
        toks = _tokenize(text)
    except Exception:
        return set()
    out: set[str] = set()
    for i, tok in enumerate(toks):
        if tok.kind != "w" or tok.text.upper() not in _REF:
            continue
        # CREATE TABLE name and DROP TABLE name define or remove; ALTER TABLE and REFERENCES name use it
        if _is_w(tok, "TABLE") and i and _is_w(toks[i - 1], "CREATE", "DROP"):
            continue
        got = _name_at(toks, i + 1)
        if got and not (got[1] < len(toks) and _is_p(toks[got[1]], "(") and _is_w(tok, "FROM")):
            out.add(got[0])
    # pgTAP names the object in a string: has_table('users'), has_view('user_orders')
    for tok in toks:
        if tok.kind == "s":
            body = tok.text[1:-1] if len(tok.text) >= 2 else ""
            if body and all(c.isalnum() or c in "_$." for c in body):
                out.add(body.rsplit(".", 1)[-1].lower())
    return out


def includes(text: str) -> list[str]:
    """Paths a SQL client include directive names, in order."""
    return [m.group(1) for m in _INCLUDE.finditer(text)]


def _resolve_include(path: str, spec: str, paths: frozenset[str]) -> str | None:
    spec = spec.replace("\\", "/")
    here = dir_of(path)
    bases = [here if here != "." else "", ""]
    for base in bases:
        cand = _norm(posixpath.join(base, spec) if base else spec)
        if cand and cand in paths and cand != path:
            return cand
    name = spec.rsplit("/", 1)[-1]
    hits = [p for p in paths if _is_sql(p) and p.rsplit("/", 1)[-1] == name and p != path]
    return hits[0] if len(hits) == 1 else None


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """SQL object name -> the SQL files that define it. uses sources already loaded."""
    defs: dict[str, list[str]] = {}
    for p in sorted(paths):
        if not _is_sql(p) or p not in sources:
            continue
        for name in defined_names(textio.decode_outside(sources[p], strip_bom=True)):
            defs.setdefault(name, []).append(p)
    return {"sql_defs": {k: tuple(v) for k, v in defs.items()}}


def _sql(path: str, text: str, f: RepoFacts) -> set[str]:
    hits: set[str] = set()
    for spec in includes(text):
        got = _resolve_include(path, spec, f.paths)
        if got:
            hits.add(got)
    defs = getattr(f, "sql_defs", {})
    for name in referenced_names(text):
        for owner in defs.get(name, ()):
            if owner != path:
                hits.add(owner)
    return hits
