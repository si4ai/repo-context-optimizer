"""concept classification integration for rco via optional hybrid-classifier.

core rco remains zero-dependency: importing rco.concepts never imports
hybrid_classifier at module load time. install the optional extra
(repo-context-optimizer[concepts]) to enable daemon or in-process scoring.
"""
from __future__ import annotations

from rco.concepts.items import ConceptItem, items_from_modules, items_from_paths
from rco.concepts.scorer import ConceptResult, ConceptScorer
from rco.concepts.signals import FileSignals, RcoSignalAdapter, shape_tokens_from_nodes

__all__ = [
    "ConceptItem",
    "ConceptResult",
    "ConceptScorer",
    "FileSignals",
    "RcoSignalAdapter",
    "items_from_modules",
    "items_from_paths",
    "shape_tokens_from_nodes",
]
