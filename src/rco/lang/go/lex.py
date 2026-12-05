"""Go's scanner rules, run by rco.lang.engine.

`...` raw strings have no escapes; "..." and '...' end at a newline.
"""
from __future__ import annotations

from rco.lang.lexkit import Lexer

LEXER = Lexer("go", raw_quotes="`", one_line=True)
