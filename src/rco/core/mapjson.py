"""The JSON form of Trees and Nodes inside `rco map` (schema rco.agentmap/2).

The stored Tree (canon.tree_to_obj, rco.tree/1) is the contract and its TreeHash
is computed from it, so it does not change. The map is read by agents, so it is
written shorter, and nothing is lost:

- `lines`: [begin, end] replaces `line_begin` and `line_end`; either may be null.
- `module`: a node leaves it out when it equals its parent's module (a top node's
  parent is its Tree). A node with no module under a parent that has one writes "".
- `hash`: the Tree's ModuleHash (the TreeHash in a forest entry).
- `extractors`: written once on the map; a Tree that differs keeps its own.
"""
from __future__ import annotations

from collections.abc import Sequence

from rco.core.model import Kind, Node, Tree

_NODE_KEYS = frozenset({"kind", "name", "path", "sig", "doc", "attrs", "children", "lines", "module"})
_TREE_KEYS = frozenset({"module", "hash", "extractors", "nodes"})


def node_to_obj(n: Node, parent_module: str = "") -> dict:
    """The node as the map writes it; parent_module is what it would inherit."""
    o: dict = {"kind": n.kind.value, "name": n.name}
    if n.path:
        o["path"] = n.path
    if n.sig:
        o["sig"] = n.sig
    if n.doc:
        o["doc"] = n.doc
    if n.attrs:
        o["attrs"] = dict(n.attrs)
    if n.children:
        o["children"] = [node_to_obj(c, n.module) for c in n.children]
    if n.line_begin is not None or n.line_end is not None:
        o["lines"] = [n.line_begin, n.line_end]
    if n.module != parent_module:
        o["module"] = n.module
    return o


def tree_to_obj(t: Tree, extractors: tuple[tuple[str, str], ...]) -> dict:
    """The Tree as the map writes it; extractors is the map's, kept here only when it differs."""
    o: dict = {"module": t.module, "hash": t.module_hash,
               "nodes": [node_to_obj(n, t.module) for n in t.nodes]}
    if t.extractors != extractors:
        o["extractors"] = [list(e) for e in t.extractors]
    return o


def common_extractors(trees: Sequence[Tree]) -> tuple[tuple[str, str], ...]:
    """The extractor list the map writes once: the first Tree's (none when there are no Trees)."""
    return trees[0].extractors if trees else ()


def _strict(o: object, allowed: frozenset[str], what: str) -> dict:
    if not isinstance(o, dict):
        raise ValueError(f"{what}: expected an object")
    extra = set(o) - allowed
    if extra:
        raise ValueError(f"{what}: unknown keys {sorted(extra)}")
    return o


def _line(v: object) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        raise ValueError("node: lines must hold positive ints or null")
    return v


def node_from_obj(o: object, parent_module: str = "") -> Node:
    o = _strict(o, _NODE_KEYS, "node")
    attrs = o.get("attrs", {})
    if not isinstance(attrs, dict):
        raise ValueError("node: attrs must be an object")
    lines = o.get("lines")
    if lines is None:
        begin = end = None
    elif isinstance(lines, list) and len(lines) == 2:
        begin, end = _line(lines[0]), _line(lines[1])
    else:
        raise ValueError("node: lines must be [begin, end]")
    module = str(o["module"]) if "module" in o else parent_module
    return Node(
        kind=Kind(o["kind"]),
        name=str(o["name"]),
        path=str(o.get("path", "")),
        sig=str(o.get("sig", "")),
        doc=str(o.get("doc", "")),
        attrs=tuple(sorted((str(k), str(v)) for k, v in attrs.items())),
        children=tuple(node_from_obj(c, module) for c in o.get("children", [])),
        line_begin=begin,
        line_end=end,
        module=module,
    )


def tree_from_obj(o: object, extractors: tuple[tuple[str, str], ...]) -> Tree:
    o = _strict(o, _TREE_KEYS, "tree")
    own = o.get("extractors")
    module = str(o["module"])
    return Tree(
        module=module,
        module_hash=str(o["hash"]),
        extractors=extractors if own is None else tuple((str(a), str(b)) for a, b in own),
        nodes=tuple(node_from_obj(n, module) for n in o["nodes"]),
    )
