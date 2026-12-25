"""Planned impact: callers, files, and selected tests for planned symbols (card 1585).

Uses the import graph (rco.ci.affected) and symbol reach/taint logic
(rco.ci.nodes) without requiring a git diff. Planned symbol names become the
taint seed instead of change() output; names that match nothing or match more
than one definition are reported rather than guessed.
"""

from __future__ import annotations

from .model import (
    SCHEMA_TOUCH,
    SymbolDef,
    MatchedSymbol,
    AmbiguousSymbol,
    TouchCaller,
    TouchResult,
)
from .symbols import (
    load_symbols,
    _index_defs,
    _walk_extracted,
    _index_extracted_defs,
    _split_query,
    _matches_qualifier,
    _resolve_queries,
    _unit_label,
)
from .selection import _select_and_callers, _reference_callers
from .run import touch
from .report import TouchReport

__all__ = [
    "SCHEMA_TOUCH",
    "SymbolDef",
    "MatchedSymbol",
    "AmbiguousSymbol",
    "TouchCaller",
    "TouchResult",
    "load_symbols",
    "_index_defs",
    "_walk_extracted",
    "_index_extracted_defs",
    "_split_query",
    "_matches_qualifier",
    "_resolve_queries",
    "_unit_label",
    "_select_and_callers",
    "_reference_callers",
    "touch",
    "TouchReport",
]
