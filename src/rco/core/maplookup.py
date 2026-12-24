"""list, search and get on the rco map JSON (card 1391).

The map is an object to look up, not text to grep. Each lookup walks
trees[].nodes[] and their children depth first, in map order, and
returns a flat list of the node objects as they are in the map (then
parts[].nodes[], the --for files' own nodes, card 1390), each with its
file as `path` when the node has none (its nearest ancestor's, card
1409) and its `module` when the map left it out (it equals the parent's),
so a result says where to open it and stands alone; no text lines. get always
returns a list, because names collide. The scripts in docs/guide/examples/map-lookup.* do the
same three on the JSON with no rco code.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from rco.core.output import Exit, UsageError

__all__ = ["LookupReport", "Query", "answer", "get", "list_nodes", "located", "name_regex", "query",
           "search", "search_score", "walk"]


def walk(map_obj: Mapping) -> Iterator[tuple[dict, str, str]]:
    """Every node, depth first, with its file and module: its own, or its nearest ancestor's.

    A node leaves `module` out when it equals its parent's (the top node's parent is its tree).
    """
    def go(nodes, file: str, module: str) -> Iterator[tuple[dict, str, str]]:
        for n in nodes:
            here = n.get("path") or file
            mod = n["module"] if "module" in n else module
            yield n, here, mod
            yield from go(n.get("children") or (), here, mod)
    for t in map_obj["trees"]:
        yield from go(t["nodes"], "", t.get("module") or "")
    for f in map_obj["parts"]:  # the --for files' own nodes (card 1390)
        yield from go(f["nodes"], f["path"], "")


def _at(n: dict, file: str, module: str) -> dict:
    """The node, with its file as `path` and its module as `module` when it has none
    (cards 1409, 1392); the map is not changed."""
    add = {}
    if file and not n.get("path"):
        add["path"] = file
    if module and "module" not in n:
        add["module"] = module
    return {**n, **add} if add else n


def located(map_obj: Mapping) -> Iterator[tuple[dict, str]]:
    """walk, with each node carrying its file as `path` and its module as `module`."""
    for n, f, m in walk(map_obj):
        yield _at(n, f, m), f


def list_nodes(map_obj: Mapping, key: str | None = None) -> list[dict]:
    """Every node; key filters by kind when some node has that kind, else by file or directory."""
    pairs = list(located(map_obj))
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


def _module(n: Mapping) -> str:
    return n["module"] if n.get("module") else ""


def _matches(n: Mapping, rx) -> bool:
    if rx.search(n.get("name") or ""):
        return True
    mod = _module(n)
    return bool(mod) and rx.search(mod) is not None


# match-quality scores for --search hits, compared with the resolved filter threshold.
# every score is >= 0.40, above the recall default 0.30, so the default keeps every regex hit;
# balanced (0.50) drops module-only hits and precision (0.70) also drops names matched mid-word.
SCORE_EXACT = 1.0    # the name is the pattern itself
SCORE_FULL = 0.90    # the regex matches the whole name
SCORE_PREFIX = 0.80  # the regex matches the name from its first character
SCORE_NAME = 0.55    # the regex matches elsewhere in the name
SCORE_MODULE = 0.40  # only the node's module matches


def search_score(n: Mapping, rx: re.Pattern, pattern: str) -> float:
    """how closely a --search hit matches: exact name > whole name > name prefix > name > module only."""
    name = n.get("name") or ""
    if name == pattern:
        return SCORE_EXACT
    if name and rx.fullmatch(name):
        return SCORE_FULL
    m = rx.search(name) if name else None
    if m is not None:
        return SCORE_PREFIX if m.start() == 0 else SCORE_NAME
    return SCORE_MODULE


def search(map_obj: Mapping, pattern: str, keep=None) -> list[dict]:
    """every node whose name or module matches the regex (re.search).

    keep, when given, is called with (node, score) for each hit and drops the hit when it
    returns False (the resolved [filters] threshold of rco map --search).
    """
    rx = name_regex(pattern)
    hits = [n for n, _ in located(map_obj) if _matches(n, rx)]
    if keep is None:
        return hits
    return [n for n in hits if keep(n, search_score(n, rx, pattern))]


def get(map_obj: Mapping, name: str) -> list[dict]:
    """Every node with exactly this name or module; always a list."""
    return [n for n, _ in located(map_obj) if n.get("name") == name or _module(n) == name]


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


@dataclass(frozen=True)
class Query:
    """One of rco map's --list, --search or --get, with its argument."""
    op: str
    arg: str


def query(list_key: str | None, pattern: str | None, name: str | None) -> Query | None:
    """The lookup asked for, checked before any map is built; None for the plain map."""
    asked = [Query(op, a) for op, a in (("list", list_key), ("search", pattern), ("get", name))
             if a is not None]
    if len(asked) > 1:
        raise UsageError("use one of --list, --search or --get")
    if asked and asked[0].op == "search":
        name_regex(asked[0].arg)
    return asked[0] if asked else None


_OPS = {"list": list_nodes, "search": search, "get": get}


def answer(report, q: Query | None, keep=None):
    """the map report itself, or the list q looks up in it (same exit code).

    keep filters --search hits by match score (see search); --list and --get ignore it.
    """
    if q is None:
        return report
    if q.op == "search":
        found = search(report.to_obj(), q.arg, keep)
    else:
        found = _OPS[q.op](report.to_obj(), q.arg)
    return LookupReport(tuple(found), report.exit_code())
