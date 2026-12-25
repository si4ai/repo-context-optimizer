from __future__ import annotations

from dataclasses import dataclass, field, replace
from rco.core.model import CONTAINERS, Kind, Node, Tree

from .words import _DOC_KINDS, symbol_doc
from .call_index import CallIndex

def with_derived_docs(t: Tree, idx: CallIndex) -> Tree:
    """Copy of t where every class, function and method with no doc gets a derived one.

    A derived doc is marked with the attr derived_doc=1. Docs already present are kept.
    """
    def rec(path: str, prefix: str, n: Node) -> Node:
        child_prefix = "" if n.kind in CONTAINERS else (
            prefix + n.name + "." if n.kind is Kind.CLASS else prefix)
        kids = tuple(rec(path, child_prefix, c) for c in n.children)
        n = replace(n, children=kids)
        if n.kind in _DOC_KINDS and not n.doc:
            qn = prefix + n.name
            text = symbol_doc(n, idx.calls.get((path, qn), ()), idx.callers.get((path, qn), ()))
            n = replace(n, doc=text, attrs=tuple(sorted(n.attrs + (("derived_doc", "1"),))))
        return n

    return replace(t, nodes=tuple(rec(top.path, "", top) for top in t.nodes))
