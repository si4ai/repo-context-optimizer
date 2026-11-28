"""Extractor registry (docs/design/tree-contract.md, section 6).

A fixed tuple, sorted by name: no entry points in Phase 1, so output
never depends on what else is installed.
"""
from __future__ import annotations

from rco.core import redact
from rco.extract.cli import CliExtractor
from rco.extract.python import PythonExtractor
from rco.extract.routes import RoutesExtractor
from rco.extract.sql import SqlExtractor
from rco.lang.spec import Extractor
from rco.registry import LANGUAGES

# the Python-side extractors here, plus one per language from rco.registry
EXTRACTORS: tuple[Extractor, ...] = tuple(sorted(
    (CliExtractor(), PythonExtractor(), RoutesExtractor(), SqlExtractor(),
     *(lang.extractor for lang in LANGUAGES)), key=lambda e: e.name))


def versions() -> tuple[tuple[str, str], ...]:
    """Sorted (name, version) of every extractor plus the redaction pass."""
    pairs = [(e.name, e.version) for e in EXTRACTORS] + [("redact", redact.VERSION)]
    return tuple(sorted(pairs))
