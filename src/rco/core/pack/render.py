"""markdown and JSON rendering of a `rco map` pack (split from core/pack.py, card 1619)."""
from __future__ import annotations

from typing import Sequence

from rco.core import canon
from rco.core.forest_model import CallSite, ForestEntry, Pack, ProseSource, is_stale, pack_to_obj
from rco.core.model import Kind, Node
from rco.core.render import node_line

LINE_CAP = 100
WARN_NAMES = 10  # names shown on the "changed since this map" line
NOOP_NOTE = ("nothing to add for these files: they import no other file in the repo; "
             "look up their parts")
NOOP_NOTES = (NOOP_NOTE,)


def _one_line(e: ForestEntry) -> str:
    if e.prose is not None and e.prose.text.strip():
        text = e.prose.text.strip().splitlines()[0]
        if e.prose.source is ProseSource.DERIVED:
            text = f"layer {e.layer}; {text}"
        line = text if len(text) <= LINE_CAP else text[: LINE_CAP - 3] + "..."
        return line + (" [stale]" if is_stale(e.prose, e.tree_hash) else "")
    bits = [f"layer {e.layer}"]
    for label, names in (("commands", e.owns.commands), ("tables", e.owns.tables),
                         ("routes", e.owns.routes)):
        if names:
            bits.append(f"{len(names)} {label}")
    return ", ".join(bits)


def _name_flags(notes: Sequence[str]) -> dict[str, str]:
    """Turn `name-in-tree: <id>: <names>` notes written by pack() into a dict."""
    out: dict[str, str] = {}
    prefix = "name-in-tree: "
    for n in notes:
        if n.startswith(prefix):
            mid, sep, names = n[len(prefix):].partition(": ")
            if sep:
                out[mid] = names
    return out


def forest_line(e: ForestEntry, name_flags: str = "") -> str:
    s = f"- {e.id}: {_one_line(e)}"
    if e.depends_on:
        s += f" (depends on: {', '.join(e.depends_on)})"
    if e.used_by:
        s += f" (used by: {', '.join(e.used_by)})"
    if name_flags:
        s += f" [name flags: {name_flags}]"
    return s


_DOC_KINDS = (Kind.CLASS, Kind.FUNCTION, Kind.METHOD)


def _tree_lines(n: Node) -> list[str]:
    """Tree lines as `rco tree` renders them, plus `  # doc` on classes and functions."""
    out: list[str] = []
    _doc_lines(n, 0, out, "")
    return out


def _doc_lines(n: Node, depth: int, out: list[str], lang: str) -> None:
    line = "  " * depth + node_line(n, lang)
    if n.kind in _DOC_KINDS and n.doc:
        line += f"  # {n.doc}"
    out.append(line)
    if n.kind is Kind.SRCMODULE:
        lang = dict(n.attrs).get("lang", "")
    for c in n.children:
        _doc_lines(c, depth + 1, out, lang)


def built_lines(p: Pack, named: bool = True) -> list[str]:
    """The freshness header: where the map came from and, if named, what changed since."""
    b = p.built
    if b is None:
        return []
    if b.behind is None:
        where = "not on HEAD's history"
    elif b.behind == 0:
        where = "current"
    else:
        where = f"{b.behind} commit{'' if b.behind == 1 else 's'} behind HEAD"
    n = len(b.differs)
    head = b.head[:7] if b.head else "none"
    if b.source == "worktree":
        tree = "included" if n == 0 else f"included ({n} file{'' if n == 1 else 's'})"
        out = [f"# built from {p.sha[:7]} ({b.source}); HEAD {head}; {where}; working tree {tree}"]
        if named and b.differs:
            shown = ", ".join(b.differs[:WARN_NAMES])
            more = f" (+{n - WARN_NAMES} more)" if n > WARN_NAMES else ""
            out.append(f"# working tree included: {shown}{more}")
        return out
    tree = "matches" if n == 0 else f"{n} file{'' if n == 1 else 's'} differ{'s' if n == 1 else ''}"
    out = [f"# built from {p.sha[:7]} ({b.source}); HEAD {head}; {where}; working tree {tree}"]
    if named and b.differs:
        shown = ", ".join(b.differs[:WARN_NAMES])
        more = f" (+{n - WARN_NAMES} more)" if n > WARN_NAMES else ""
        out.append(f"# warning: changed since this map: {shown}{more}")
    return out


def call_line(c: CallSite) -> str:
    """`- path:line: source line`, cut to LINE_CAP around the name so the name stays."""
    text = c.text
    if len(text) > LINE_CAP:
        i = max(text.find(c.name), 0)
        if i + len(c.name) <= LINE_CAP - 3:
            text = text[: LINE_CAP - 3] + "..."
        else:
            text = "..." + text[i: i + LINE_CAP - 6] + "..."
    return f"- {c.path}:{c.line}: {text}"


def pack_markdown(p: Pack, for_label: str = "") -> str:
    """The same object as markdown (`rco map --format markdown`); nothing is counted here."""
    noop = next((n for n in NOOP_NOTES if n in p.notes), None)
    if noop:
        # card 1341: one short body line; a staleness warning or the
        # "working tree included" names line still follows when it applies
        extra = [x for x in built_lines(p)
                 if x.startswith("# warning:") or x.startswith("# working tree included:")]
        return "\n".join([f"# rco map  (SHA={p.sha[:7]}): {noop}", *extra, *_part_lines(p)]) + "\n"
    flagged = _name_flags(p.notes)
    out = [f"# rco map  (SHA={p.sha[:7]})"]
    out += built_lines(p, named=bool(p.trees) or bool(for_label))
    out += ["", "## Forest"]
    out += [forest_line(e, flagged.get(e.id, "")) for e in p.forest]
    if p.trees:
        out += ["", f"## Trees (files imported by --for {for_label}; the --for files are under Own files)"
                if for_label else "## Trees"]
        prev = None
        for t in p.trees:
            if t.module != prev:
                out.append(f"### {t.module}")
                prev = t.module
            for n in t.nodes:
                out += _tree_lines(n)
    if p.calls:
        out += ["", "## Call sites (changed public names of the --for files, "
                "first use in each file that imports them)"]
        out += [call_line(c) for c in p.calls]
    out += _part_lines(p)
    return "\n".join(out) + "\n"


def _part_lines(p: Pack) -> list[str]:
    """The --for files' parts (card 1390): what changed against base, then the outline."""
    if not p.parts:
        return []
    out = ["", "## Own files (`parts`: the --for files' nodes; look these up instead of reading the file)"]
    for f in p.parts:
        if f.changed is None:
            out.append(f"### {f.path}  (no base: the outline)")
        else:
            out.append(f"### {f.path}  (against {f.base[:7]}: "
                       f"changed {', '.join('.'.join(k) for k in f.changed) or 'none'}"
                       + (f"; removed {', '.join('.'.join(k) for k in f.removed)}" if f.removed else "")
                       + ")")
        for n in f.nodes:
            out += _tree_lines(n)
    return out


def map_json(p: Pack) -> bytes:
    """The bytes `rco map` emits as JSON (the default format)."""
    return canon.canonical_json(pack_to_obj(p)) + b"\n"
