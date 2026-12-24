"""`rco map` (Phase 2 step 5, README slice 5, thin; forest-contract section 4; card 1388).

The map is the repo Forest and, with --for, the signatures of the files the
--for files import (one hop in the file import graph, across module
boundaries, including same-folder imports; card 1340). The --for files' own
nodes are in parts, not trees (card 1390): their outline, and with a base the
nodes that changed, so the agent looks them up instead of reading the file.
Imported files are ranked by distance from the --for files: files more --for
files import come first, then files whose directory is nearer, then by path.
Raw files are fetched on demand. With --for, the Forest holds only the owning
modules and their one-hop modules (card 1342); hop lists put test modules
after non-test modules. When the --for files import nothing in the repo and
have no call sites, the map is a one-line skip note (card 1341). With a base
(replay passes the commit's parent; a working-tree map uses HEAD), a Call
sites section gives the first use of each changed public name of a --for
file in each file that imports it (card 1360).

Without --for, the map also holds every Tree at the SHA, as stored (the
store's Tree JSON, or the same Trees built from git). There is no size cap
(card 1388): nothing is cut. `used` is the estimated
tokens of the JSON `rco map` emits (o200k_base when tiktoken is installed,
otherwise characters / 3.5; card 1343), measured from that JSON, never from
the markdown rendering.
"""
from __future__ import annotations

from rco.core.pack.import_rank import _dir_distance, _hop_key, _is_test_module, rank_imports
from rco.core.pack.stored_edges import (
    _code_sources,
    _edges_key,
    _live_sha,
    _map_from_store,
    live_sha,
    preload_edges,
    stored_edges,
)
from rco.core.pack.parts import (
    _call_sites,
    _call_sites_of,
    _changed,
    _contracts,
    _node_table,
    _parts,
)
from rco.core.pack.import_slice import _WORD, _export_slice, _slice_symbol, names_in, slice_imported
from rco.core.pack.render import (
    LINE_CAP,
    NOOP_NOTE,
    NOOP_NOTES,
    WARN_NAMES,
    _DOC_KINDS,
    _doc_lines,
    _name_flags,
    _one_line,
    _part_lines,
    _tree_lines,
    built_lines,
    call_line,
    forest_line,
    map_json,
    pack_markdown,
)
from rco.core.pack.run import (
    PackReport,
    _USED_MARK,
    _built,
    _measure,
    _noop_pack,
    empty_pack,
    event_fields,
    live_pack,
    pack,
)

__all__ = [
    "LINE_CAP",
    "NOOP_NOTE",
    "NOOP_NOTES",
    "PackReport",
    "WARN_NAMES",
    "_DOC_KINDS",
    "_USED_MARK",
    "_WORD",
    "_built",
    "_call_sites",
    "_call_sites_of",
    "_changed",
    "_code_sources",
    "_contracts",
    "_dir_distance",
    "_doc_lines",
    "_edges_key",
    "_export_slice",
    "_hop_key",
    "_is_test_module",
    "_live_sha",
    "_map_from_store",
    "_measure",
    "_name_flags",
    "_node_table",
    "_noop_pack",
    "_one_line",
    "_part_lines",
    "_parts",
    "_slice_symbol",
    "_tree_lines",
    "built_lines",
    "call_line",
    "empty_pack",
    "event_fields",
    "forest_line",
    "live_pack",
    "live_sha",
    "map_json",
    "names_in",
    "pack",
    "pack_markdown",
    "preload_edges",
    "rank_imports",
    "slice_imported",
    "stored_edges",
]
