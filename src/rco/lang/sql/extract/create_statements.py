"""CREATE TABLE, VIEW, INDEX and routine readers of the SQL schema extractor (split from lang/sql/extract.py, card 1619)."""
from __future__ import annotations

from rco.core.model import Kind, Node

from rco.lang.sql.extract.tokenizer import (
    _Tok,
    _first_line,
    _ident,
    _is_p,
    _is_w,
    _render,
    _unquote,
)
from rco.lang.sql.extract.reader import _Reader, _group_seps, _split, _take_expr


_TABLE_CONSTRAINT = {"PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN",
                     "CHECK", "FULLTEXT", "SPATIAL", "EXCLUDE", "PERIOD", "LIKE"}


def _cols(group: list[_Tok]) -> str:
    items = []
    for item in _split(group):
        plain = item[0].kind in ("w", "q") and not (
            len(item) > 2 and _is_p(item[1], "(") and item[2].kind != "n")
        if plain:
            head = _ident(item[0])
            rest = item[1:]
            s = head + (_render(rest) if rest and _is_p(rest[0], "(") else
                        (" " + _render(rest) if rest else ""))
        else:
            s = _render(item)
        items.append(s)
    return "(" + ",".join(items) + ")"


def _index_from_constraint(item: list[_Tok]) -> Node | None:
    r = _Reader(item)
    cname = ""
    if r.accept("CONSTRAINT"):
        t = r.peek()
        if t is not None and t.kind in ("w", "q") and not _is_w(
                t, "PRIMARY", "UNIQUE", "FOREIGN", "CHECK"):
            cname = _ident(r.take())
    if r.accept_seq("PRIMARY", "KEY"):
        prefix, name = "PRIMARY ", "PRIMARY"
    elif r.accept("UNIQUE"):
        r.accept("KEY", "INDEX")
        prefix, name = "UNIQUE ", cname
    elif r.accept("FULLTEXT", "SPATIAL"):
        prefix = r.toks[r.i - 1].text.upper() + " "
        r.accept("KEY", "INDEX")
        name = cname
    elif r.accept("KEY", "INDEX"):
        prefix, name = "", cname
    else:
        return None     # FOREIGN KEY, CHECK, EXCLUDE: not part of the Tree yet
    while r.peek() is not None and not _is_p(r.peek(), "("):
        t = r.take()
        if not name and t.kind in ("w", "q") and not _is_w(t, "USING", "BTREE", "HASH"):
            name = _ident(t)
    if r.peek() is None:
        return None
    group = r.group()
    if not name:
        first = _split(group)
        name = _ident(first[0][0]) if first and first[0][0].kind in ("w", "q") else "index"
    return Node(Kind.INDEX, name, sig=prefix + _cols(group))


def _column(item: list[_Tok], sep_after: _Tok | None) -> Node:
    name_tok = item[0]
    sig_toks: list[_Tok] = []
    default = ""
    comment = ""
    j = 1
    while j < len(item):
        t = item[j]
        if _is_w(t, "DEFAULT"):
            k = _take_expr(item, j + 1)
            default = _render(item[j + 1:k])
            j = k
            continue
        if _is_w(t, "COMMENT") and j + 1 < len(item) and item[j + 1].kind == "s":
            comment = _first_line(_unquote(item[j + 1]))
            j += 2
            continue
        sig_toks.append(t)
        j += 1
    trail = (sep_after.trail if sep_after is not None else "") or item[-1].trail
    doc = comment or name_tok.lead or trail
    return Node(Kind.COLUMN, _ident(name_tok), sig=_render(sig_toks, check_idents=True),
                doc=doc, attrs=(("default", default),) if default else ())


def _table_body(group: list[_Tok], seps: dict[int, _Tok]) -> list[Node]:
    children: list[Node] = []
    for item in _split(group):
        first = item[0]
        if first.kind == "w" and first.text.upper() in _TABLE_CONSTRAINT:
            idx = _index_from_constraint(item)
            if idx is not None:
                children.append(idx)
            continue
        if first.kind not in ("w", "q"):
            continue
        children.append(_column(item, seps.get(id(item[-1]))))
    return children


def _options_comment(r: _Reader) -> str:
    """Scan table or routine options to the end of the statement; COMMENT text."""
    doc = ""
    while True:
        t = r.peek()
        if t is None or t.kind == "sep" or _is_w(t, "CREATE"):
            return doc
        if _is_w(t, "COMMENT"):
            r.i += 1
            if _is_p(r.peek(), "="):
                r.i += 1
            if r.peek() is not None and r.peek().kind == "s":
                doc = doc or _first_line(_unquote(r.take()))
            continue
        if _is_p(t, "("):
            r.group()
            continue
        r.i += 1


_ALIAS_STOP = {"END", "NULL", "TRUE", "FALSE", "DISTINCT", "ALL"}


def _view_columns(r: _Reader) -> list[Node]:
    """Names of the top-level SELECT list after AS."""
    while r.peek() is not None and r.peek().kind != "sep" and not _is_w(r.peek(), "SELECT"):
        if _is_w(r.peek(), "CREATE"):
            return []
        if _is_p(r.peek(), "("):
            r.group()      # WITH ... AS (...) and friends
            continue
        r.i += 1
    if not r.accept("SELECT"):
        return []
    r.accept("DISTINCT", "ALL")
    items: list[_Tok] = []
    while True:
        t = r.peek()
        if t is None or t.kind == "sep" or _is_w(t, "FROM", "CREATE", "WHERE", "UNION"):
            break
        if _is_p(t, "("):
            items.append(t)
            items.extend(r.group())
            items.append(_Tok("p", ")", 0))
            continue
        items.append(r.take())
    names: list[Node] = []
    for item in _split(items):
        last = item[-1]
        name = ""
        if len(item) >= 2 and _is_w(item[-2], "AS") and last.kind in ("w", "q"):
            name = _ident(last)
        elif last.kind in ("w", "q") and not _is_w(last, *_ALIAS_STOP):
            if len(item) == 1 or _is_p(item[-2], ".") or item[-2].kind in ("w", "q") \
                    or _is_p(item[-2], ")"):
                name = _ident(last)
        if name:
            names.append(Node(Kind.COLUMN, name))
    return names


_RET_STOP = {"NOT", "DETERMINISTIC", "READS", "MODIFIES", "NO", "CONTAINS", "LANGUAGE",
             "SQL", "COMMENT", "BEGIN", "AS", "RETURN", "IMMUTABLE", "STABLE", "VOLATILE",
             "STRICT", "SECURITY", "CALLED", "PARALLEL", "COST", "ROWS", "LEAKPROOF",
             "SET", "WINDOW", "EXTERNAL", "DECLARE", "SELECT", "CREATE", "SUPPORT"}
_MODES = {"IN", "OUT", "INOUT", "VARIADIC"}


def _param(item: list[_Tok]) -> str:
    parts: list[str] = []
    j = 0
    if _is_w(item[0], *_MODES) and len(item) > 1:
        parts.append(item[0].text.upper())
        j = 1
    rest = item[j:]
    if len(rest) >= 2 and rest[0].kind in ("w", "q") and rest[1].kind in ("w", "q"):
        parts.append(_ident(rest[0]))
        rest = rest[1:]
    if rest:
        parts.append(_render(rest))
    return " ".join(parts)


def _routine(r: _Reader) -> tuple[str, str]:
    """(sig, COMMENT doc) of a procedure or function; cursor after its header."""
    params = r.group() if _is_p(r.peek(), "(") else []
    sig = "(" + ", ".join(_param(p) for p in _split(params)) + ")"
    if r.accept("RETURNS"):
        ret: list[_Tok] = []
        while True:
            t = r.peek()
            if t is None or t.kind in ("sep", "s") or _is_w(t, *_RET_STOP):
                break
            if _is_p(t, "("):
                ret.append(t)
                ret.extend(r.group())
                ret.append(_Tok("p", ")", 0))
                continue
            ret.append(r.take())
        sig += " RETURNS " + _render(ret)
    doc = ""
    for _ in range(64):
        t = r.peek()
        if t is None or t.kind == "sep" or _is_w(
                t, "BEGIN", "AS", "RETURN", "CREATE", "DECLARE", "SELECT", "INSERT",
                "UPDATE", "DELETE", "CALL", "IF"):
            break
        if t.kind == "s":
            break
        r.i += 1
        if _is_w(t, "COMMENT") and r.peek() is not None and r.peek().kind == "s":
            doc = _first_line(_unquote(r.take()))
    return sig, doc


def _skip_definer(r: _Reader) -> None:
    if not _is_p(r.peek(), "="):
        return
    r.i += 1
    t = r.take()
    if _is_p(r.peek(), "(") and _is_w(t, "CURRENT_USER"):
        r.group()
    if _is_p(r.peek(), "@"):
        r.i += 2


def _create(r: _Reader, path: str, seps: dict[int, _Tok],
            pending_idx: list[tuple[str, Node]]) -> Node | None:
    create_tok = r.take()
    temp = False
    unique = ""
    while True:
        t = r.peek()
        if t is None:
            return None
        u = t.text.upper() if t.kind == "w" else ""
        if u in ("OR",) and _is_w(r.peek(1), "REPLACE"):
            r.i += 2
        elif u in ("TEMPORARY", "TEMP"):
            temp = True
            r.i += 1
        elif u in ("UNLOGGED", "GLOBAL", "LOCAL", "MATERIALIZED", "RECURSIVE", "AGGREGATE",
                   "CLUSTERED", "NONCLUSTERED", "ONLINE", "OFFLINE"):
            r.i += 1
        elif u in ("UNIQUE", "FULLTEXT", "SPATIAL"):
            unique = u + " "
            r.i += 1
        elif u in ("ALGORITHM", "DEFINER"):
            r.i += 1
            _skip_definer(r)
        elif u == "SQL" and _is_w(r.peek(1), "SECURITY"):
            r.i += 3
        else:
            break
    obj = r.take().text.upper() if r.peek() is not None and r.peek().kind == "w" else ""
    if obj not in ("TABLE", "VIEW", "INDEX", "PROCEDURE", "FUNCTION"):
        return None
    r.accept("CONCURRENTLY")
    r.accept_seq("IF", "NOT", "EXISTS")
    if obj == "INDEX":
        name = ""
        if not _is_w(r.peek(), "ON"):
            q = r.qname()
            name = q[0] if q else ""
        if not r.accept("ON"):
            return None
        r.accept("ONLY")
        q = r.qname()
        if q is None:
            return None
        while r.peek() is not None and not _is_p(r.peek(), "(") and r.peek().kind != "sep":
            r.i += 1
        if not _is_p(r.peek(), "("):
            return None
        group = r.group()
        if not name:
            first = _split(group)
            name = _ident(first[0][0]) if first and first[0][0].kind in ("w", "q") else "index"
        pending_idx.append((q[0], Node(Kind.INDEX, name, sig=unique + _cols(group),
                                       doc=create_tok.lead)))
        return None
    q = r.qname()
    if q is None:
        return None
    name = q[0]
    if obj in ("PROCEDURE", "FUNCTION"):
        sig, doc = _routine(r)
        return Node(Kind.PROCEDURE, name, path, sig=sig, doc=doc or create_tok.lead)
    if obj == "VIEW":
        cols: list[Node] = []
        if _is_p(r.peek(), "("):
            cols = [Node(Kind.COLUMN, _ident(c[0])) for c in _split(r.group())
                    if c[0].kind in ("w", "q")]
        if not cols:
            cols = _view_columns(r)
        doc = _options_comment(r)
        return Node(Kind.VIEW, name, path, doc=doc or create_tok.lead, children=tuple(cols))
    # TABLE
    children: list[Node] = []
    if _is_p(r.peek(), "("):
        children = _table_body(_group_seps(r, seps), seps)
    doc = _options_comment(r)
    if temp:
        return None
    return Node(Kind.TABLE, name, path, doc=doc or create_tok.lead, children=tuple(children))
