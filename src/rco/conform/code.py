"""code adapters by language, chosen through rco.registry (no language names here)."""
from __future__ import annotations

from rco.conform.adapters import CodeAdapter
from rco.conform.python_ast import PythonAstAdapter
from rco.conform.sql import SqlAdapter
from rco.registry import lang_of

ADAPTERS: tuple[CodeAdapter, ...] = (PythonAstAdapter(), SqlAdapter())


def adapter_for(path: str) -> CodeAdapter | None:
    """the code adapter for a repo path, or None when conform reads no code there."""
    lang = lang_of(path)
    for adapter in ADAPTERS:
        if adapter.language == lang:
            return adapter
    return None
