"""Public contracts, changed names and their call sites in importers (cards 1359 and 1360).

`rco replay` and `rco metrics measure` (through rco.measure.meter) and
`rco pack` share these, so the pack's call-site lines and the replay's
call-site coverage use one definition of a changed public name.
"""
from __future__ import annotations

import re
from typing import Iterable


def public_contract(path: str, data: bytes | None) -> frozenset[tuple]:
    """Public names and their contract shapes in one file. Empty when there is no file."""
    if not data:
        return frozenset()
    from rco.core import build
    from rco.lang.common import is_public
    from rco.core.model import Kind, SourceFile

    containers = {Kind.FILE, Kind.PYMODULE, Kind.SRCMODULE}
    public_kinds = {
        Kind.CLASS, Kind.FUNCTION, Kind.METHOD, Kind.FIELD, Kind.CONSTANT,
        Kind.EXPORT, Kind.COMMAND, Kind.FLAG, Kind.TABLE, Kind.VIEW,
        Kind.COLUMN, Kind.INDEX, Kind.PROCEDURE, Kind.ROUTE,
    }
    out: set[tuple] = set()

    def rec(n, parent: str) -> None:
        qn = f"{parent}.{n.name}" if parent and n.kind not in containers else n.name
        if n.kind in public_kinds and is_public(n.name):
            sig, attrs = n.shape()
            out.add((n.kind.value, qn, sig, attrs))
        child_parent = "" if n.kind in containers else qn
        for c in n.children:
            rec(c, child_parent)

    src = SourceFile(path, "", data)
    for n in build.nodes_for(src):
        rec(n, "")
    return frozenset(out)


def changed_names(path: str, base_data: bytes | None, head_data: bytes | None) -> frozenset[str]:
    """Public qualnames (and their last component) whose contract changed."""
    before: dict[tuple[str, str], set[tuple]] = {}
    after: dict[tuple[str, str], set[tuple]] = {}
    for table, data in ((before, base_data), (after, head_data)):
        for k, q, s, a in public_contract(path, data):  # overloads share a name: keep every shape
            table.setdefault((k, q), set()).add((s, a))
    names: set[str] = set()
    for key in set(before) | set(after):
        if before.get(key) != after.get(key):
            qn = key[1]
            names.add(qn)
            tail = qn.replace(" ", ".").rsplit(".", 1)[-1]
            if tail:
                names.add(tail)
    return frozenset(names)


def call_sites(importer_text: str, names: Iterable[str]) -> tuple[str, ...]:
    """Changed public names that appear as identifiers in an importer."""
    found: list[str] = []
    for n in sorted(set(names)):
        if len(n) < 2:
            continue
        if re.search(rf"\b{re.escape(n)}\b", importer_text):
            found.append(n)
    return tuple(found)


def first_use(importer_text: str, name: str) -> tuple[int, str] | None:
    """(1-based line number, stripped line) of the first identifier use of name, or None."""
    m = re.search(rf"\b{re.escape(name)}\b", importer_text)
    if m is None:
        return None
    start = importer_text.rfind("\n", 0, m.start()) + 1
    end = importer_text.find("\n", m.end())
    line = importer_text[start:] if end < 0 else importer_text[start:end]
    return importer_text.count("\n", 0, m.start()) + 1, line.strip()
