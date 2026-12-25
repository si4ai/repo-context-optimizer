"""Literal, regex, combo, structure, text, and archive-name suspect scanning."""

from __future__ import annotations

from .literals import (
    _FILE_RX,
    _LITERALS,
    _file_rx,
    _units,
    literals,
    _applicable,
    _MATCHER_CACHE,
    _CONCAT_HINT,
    _trie_regex,
    _lit_matcher,
    _scan_literals,
    _rx_lines,
)
from .line_scan import (
    _candidates,
    _long_lines,
    scan_text,
    _scan_text_with_caps,
    _spaced,
)
from .combos import _COMBOS, combos, _behavior_hits_with_caps, _lit_lines
from .layer_checks import structure_hits, text_hits
from .archive_names import _ARCHIVE_TOP, archive_name_hits, _own_name_hit

__all__ = [
    "_FILE_RX",
    "_LITERALS",
    "_file_rx",
    "_units",
    "literals",
    "_applicable",
    "_MATCHER_CACHE",
    "_CONCAT_HINT",
    "_trie_regex",
    "_lit_matcher",
    "_scan_literals",
    "_rx_lines",
    "_candidates",
    "_long_lines",
    "scan_text",
    "_scan_text_with_caps",
    "_spaced",
    "_COMBOS",
    "combos",
    "_behavior_hits_with_caps",
    "_lit_lines",
    "structure_hits",
    "text_hits",
    "_ARCHIVE_TOP",
    "archive_name_hits",
    "_own_name_hit",
]
