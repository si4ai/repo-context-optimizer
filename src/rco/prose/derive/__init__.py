"""Derived prose: deterministic text from extracted facts, never from a model.

Used where nothing can be mined (no docstring, no leading comment, no
README). Two levels:

- symbol_doc: one line for a function, method or class with no doc, from
  its name, signature, the in-repo names it calls, and its in-repo callers.
- module_prose: one line for a Forest entry with no mined prose, from the
  names its Tree defines and what it owns.

Every name derived text cites comes from the Tree or the call index, so
the name-in-Tree check holds. Same inputs, same bytes.
"""

from __future__ import annotations

from .words import (
    DERIVED_PROMPT_VERSION,
    LIST_MAX,
    _FN_KINDS,
    _DOC_KINDS,
    _KW,
    name_words,
    _split_top,
    params_and_return,
    _names,
    _counted,
    symbol_doc,
    module_prose,
)
from .call_index import (
    Sym,
    _WORD,
    _WORDS,
    CallIndex,
    _label,
    _imp,
    _py_call_facts,
    _py_calls,
    _alts,
    _src_calls,
    _defs,
    call_index,
)
from .derived_docs import with_derived_docs

__all__ = [
    "DERIVED_PROMPT_VERSION",
    "LIST_MAX",
    "_FN_KINDS",
    "_DOC_KINDS",
    "_KW",
    "name_words",
    "_split_top",
    "params_and_return",
    "_names",
    "_counted",
    "symbol_doc",
    "module_prose",
    "Sym",
    "_WORD",
    "_WORDS",
    "CallIndex",
    "_label",
    "_imp",
    "_py_call_facts",
    "_py_calls",
    "_alts",
    "_src_calls",
    "_defs",
    "call_index",
    "with_derived_docs",
]
