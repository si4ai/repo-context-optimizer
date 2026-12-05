"""Java's scanner rules (card 1362), run by rco.lang.engine.

\"\"\" text blocks, single-line "string" and 'c' literals; ` is no quote.
"""
from __future__ import annotations

from rco.lang.lexkit import Lexer, text_block

LEXER = Lexer("java", strings=text_block, string_chars='"', no_quote="`", one_line=True)
