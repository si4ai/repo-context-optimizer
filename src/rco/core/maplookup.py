"""list, search and get on the rco map JSON (card 1391).

The map is an object to look up, not text to grep. Each lookup walks
trees[].nodes[] and their children depth first, in map order, and
returns a flat list of the node objects as they are in the map: no copy
with new fields and no text lines. get always returns a list, because
names collide. The scripts in docs/guide/examples/map-lookup.* do the
same three on the JSON with no rco code.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from rco.core.output import Exit, UsageError

__all__ = ["LookupReport", "get", "list_nodes", "name_regex", "search", "walk"]


def walk(map_obj: Mapping) -> Iterator[tuple[dict, str]]:
    """Every node, depth first, with its file: its own path or its nearest ancestor's."""
    def go(nodes, file: str) -> Iterator[tuple[dict, str]]:
        for n in nodes:
            here = n.get("path") or file
            yield n, here
            yield from go(n.get("children") or (), here)
    for t in map_obj.get("trees") or ():
        yield from go(t.get("nodes") or (), "")


def list_nodes(map_obj: Mapping, key: str | None = None) -> list[dict]:
    """Every node; key filters by kind when some node has that kind, else by file or directory."""
    pairs = list(walk(map_obj))
    if not key:
        return [n for n, _ in pairs]
    if any(n.get("kind") == key for n, _ in pairs):
        return [n for n, _ in pairs if n.get("kind") == key]
    d = key.rstrip("/") + "/"
    return [n for n, f in pairs if f == key or f.startswith(d)]


def name_regex(pattern: str) -> re.Pattern:
    """The --search regex, or a usage error before any map is built."""
    try:
        return re.compile(pattern)
    except re.error as e:
        raise UsageError(f"--search {pattern!r}: {e}") from None


def search(map_obj: Mapping, pattern: str) -> list[dict]:
    """Every node whose name matches the regex (re.search)."""
    rx = name_regex(pattern)
    return [n for n, _ in walk(map_obj) if rx.search(n.get("name", ""))]


def get(map_obj: Mapping, name: str) -> list[dict]:
    """Every node with exactly this name; always a list."""
    return [n for n, _ in walk(map_obj) if n.get("name") == name]


@dataclass(frozen=True)
class LookupReport:
    """The list a lookup returns; markdown is one line per node."""
    nodes: tuple
    exit: Exit = Exit.OK

    def to_obj(self) -> list:
        return list(self.nodes)

    def to_markdown(self) -> str:
        lines = []
        for n in self.nodes:
            sig = f" {n['sig']}" if n.get("sig") else ""
            where = f"  ({n['path']})" if n.get("path") else ""
            lines.append(f"- {n.get('kind', '')} {n.get('name', '')}{sig}{where}")
        return "\n".join(lines) + "\n" if lines else "(no nodes)\n"

    def exit_code(self) -> Exit:
        return self.exit
