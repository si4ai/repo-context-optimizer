"""Shared with/without file and token counts (cards 1351 and 1359).

`without` is the changed files, plus the in-repo files they import (one hop),
plus the in-repo files that import a changed file whose public signature
changed (card 1359). `with` is the pack plus the changed files (the files
the agent still opens). A skipped pack (nothing to add) is a tie: with
equals without.

The files counted are defined by `read_set`. `metrics.measure` and
`rco replay` both use it, including the no-loss / call-site coverage
check. public_contract, changed_names and call_sites live in rco.core.contract
so the pack's call-site lines (card 1360) use the same definition.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from rco.core.contract import call_sites, changed_names, public_contract

__all__ = ["arms", "call_site_in_pack", "call_sites", "changed_names", "interface_changed",
           "merge_graphs", "pack_is_skipped", "public_contract", "read_set", "reverse_graph"]


def arms(*, changed_tokens: int, imported_tokens: int, pack_tokens: int,
         skipped: bool, n_changed: int, n_imported: int,
         importer_tokens: int = 0, n_importers: int = 0) -> tuple[dict, dict]:
    """Return (without, with) file and token counts under the shared definition."""
    without = {"files": n_changed + n_imported + n_importers,
               "tokens": changed_tokens + imported_tokens + importer_tokens}
    if skipped:
        with_ = {"files": without["files"], "tokens": without["tokens"],
                 "pack_tokens": 0, "pack_skipped": True,
                 "changed_tokens": changed_tokens}
        return without, with_
    return without, {"files": n_changed + 1,
                     "tokens": pack_tokens + changed_tokens,
                     "pack_tokens": pack_tokens, "pack_skipped": False,
                     "changed_tokens": changed_tokens}


def pack_is_skipped(pack_text: str) -> bool:
    """True when there is no pack, or the pack is a nothing-to-add note."""
    if not pack_text.strip():
        return True
    from rco.core.pack import NOOP_NOTES
    return any(n in pack_text for n in NOOP_NOTES)


def merge_graphs(*graphs: Mapping[str, Sequence[str]] | None) -> dict[str, tuple[str, ...]]:
    """The union of forward import edges from one or more file graphs."""
    out: dict[str, set[str]] = {}
    for g in graphs:
        if not g:
            continue
        for k, vs in g.items():
            out.setdefault(k, set()).update(vs)
    return {k: tuple(sorted(v)) for k, v in out.items()}


def reverse_graph(graph: Mapping[str, Sequence[str]]) -> dict[str, tuple[str, ...]]:
    """path -> files that import it (one hop)."""
    out: dict[str, set[str]] = {}
    for src, dests in graph.items():
        for d in dests:
            out.setdefault(d, set()).add(src)
    return {k: tuple(sorted(v)) for k, v in out.items()}


def interface_changed(path: str, base_data: bytes | None, head_data: bytes | None) -> bool:
    """True when a file's public signatures differ between base and head."""
    return public_contract(path, base_data) != public_contract(path, head_data)


def read_set(changed: Iterable[str], graph: Mapping[str, Sequence[str]],
             interface_changed_paths: Iterable[str] = (),
             importer_graph: Mapping[str, Sequence[str]] | None = None
             ) -> tuple[list[str], list[str], list[str]]:
    """Changed files, forward imports (one hop), and importers of interface changes.

    The three lists are disjoint and stable. `importer_graph` defaults to
    `graph`; pass a union of base and head graphs so a deleted file still
    finds the files that imported it.
    """
    changed_list = list(dict.fromkeys(changed))
    seen = set(changed_list)
    imported: list[str] = []
    for p in changed_list:
        for q in graph.get(p, ()):
            if q not in seen:
                seen.add(q)
                imported.append(q)
    imported.sort()
    rev = reverse_graph(importer_graph if importer_graph is not None else graph)
    importers: list[str] = []
    for p in dict.fromkeys(interface_changed_paths):
        for q in rev.get(p, ()):
            if q not in seen:
                seen.add(q)
                importers.append(q)
    importers.sort()
    return changed_list, imported, importers


def call_site_in_pack(pack_text: str, importer_path: str, name: str) -> bool:
    """True when the pack mentions both the importer and the changed name.

    This is the 0.1.8 coverage check, unchanged. Since card 1360 the pack has
    call-site lines for this; a hop one-liner alone is still not enough unless
    it also carries the name.
    """
    if not pack_text or name not in pack_text:
        return False
    from rco.registry import drop_dotted_ext
    hints = [
        importer_path,
        importer_path.rsplit("/", 1)[-1],
        drop_dotted_ext(importer_path.replace("/", ".")),
    ]
    return any(h and h in pack_text for h in hints)
