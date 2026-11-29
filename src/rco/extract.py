"""Extractor registry (docs/design/tree-contract.md, section 6).

A fixed tuple, sorted by name: no entry points in Phase 1, so output
never depends on what else is installed. It holds every registry
language's extractors (rco.lang.<language>) and the SQL extractor.
"""
from __future__ import annotations

from rco.core import redact
from rco.lang.spec import Extractor
from rco.lang.sql.extract import SqlExtractor
from rco.registry import LANGUAGES

EXTRACTORS: tuple[Extractor, ...] = tuple(sorted(
    (SqlExtractor(), *(e for lang in LANGUAGES for e in (lang.extractor, *lang.extractors))),
    key=lambda e: e.name))


def versions() -> tuple[tuple[str, str], ...]:
    """Sorted (name, version) of every extractor plus the redaction pass."""
    pairs = [(e.name, e.version) for e in EXTRACTORS] + [("redact", redact.VERSION)]
    return tuple(sorted(pairs))
