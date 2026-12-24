"""slicing imported trees down to the names the --for files use (split from core/pack.py, card 1619)."""
from __future__ import annotations

from dataclasses import replace
import re
from collections.abc import Iterable
from typing import Sequence

from rco.core.model import CONTAINERS, Kind, Node, Tree



_WORD = re.compile(r"[a-zA-Z_$][\w$]*")


def names_in(code, paths: Iterable[str]) -> set[str]:
    """The identifiers the --for files name, plus the original name of every `x as y`
    alias whose alias `y` they name (`rco map --for` outlines only these).

    Read through ForNamesReader, which keeps the names by blob id: a warm run reads no
    --for blob again (card 1582)."""
    from rco.core.views import ForNamesReader
    paths = [p for p in paths if p in code]
    got = code.reader.like(ForNamesReader).get(code, paths) if paths else {}
    words: set[str] = set()
    aliases: list[tuple[str, str]] = []
    for ids, pairs in got.values():
        words.update(ids)
        aliases += [(a, b) for a, b in pairs]
    for _ in range(len(aliases) + 1):
        new = {a for a, b in aliases if b in words} - words
        if not new:
            break
        words |= new
    return words


def _export_slice(n: Node, names: set[str]) -> Node | None:
    """An export list cut to the names the --for files name; None when none is."""
    import json
    try:
        xs = json.loads(n.sig)
    except ValueError:
        xs = None
    if not isinstance(xs, list):
        return n
    kept = [x for x in xs if isinstance(x, str) and x in names]
    if not kept:
        return None
    return replace(n, sig=json.dumps(kept)) if len(kept) < len(xs) else n


def _slice_symbol(n: Node, names: set[str]) -> Node | None:
    """A symbol of an imported file when the --for files name it, else None. A container
    (class, table, ...) none of whose own name is named stays only for the members that are."""
    if n.kind is Kind.EXPORT:
        return _export_slice(n, names)
    if n.name in names or n.name.lstrip("-") in names:
        return n
    if n.kind in (Kind.FUNCTION, Kind.METHOD, Kind.FIELD, Kind.CONSTANT, Kind.FLAG,
                  Kind.COLUMN, Kind.INDEX) or not n.children:
        return None
    kids = tuple(k for k in (_slice_symbol(c, names) for c in n.children) if k is not None)
    return replace(n, children=kids) if kids else None


def slice_imported(trees: Sequence[Tree], names: set[str]) -> list[Tree]:
    """The imported files' outlines cut to the symbols the --for files name.

    A file none of whose symbols is named keeps its whole outline (the --for files can
    use it through a namespace, a side effect or selectors).
    """
    out: list[Tree] = []
    for t in trees:
        nodes: list[Node] = []
        for top in t.nodes:
            if top.kind in CONTAINERS:
                kids = tuple(k for k in (_slice_symbol(c, names) for c in top.children) if k is not None)
                nodes.append(replace(top, children=kids))
            elif top.kind is Kind.COMMAND:
                words = set(_WORD.findall(top.name))
                if words & names or any(c.name.lstrip("-") in names or c.name in names
                                        for c in top.children):
                    nodes.append(top)
            else:
                k = _slice_symbol(top, names)
                if k is not None:
                    nodes.append(k)
        if nodes and not any(n.children or n.kind not in CONTAINERS for n in nodes) \
                and any(n.children for n in t.nodes):
            # the --for files name none of this file's symbols (a side-effect import, a
            # stylesheet, a namespace import): keep its whole outline
            nodes = list(t.nodes)
        if nodes:
            out.append(replace(t, nodes=tuple(nodes)))
    return out
