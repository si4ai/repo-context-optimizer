"""CSS scanner rules (card 1369), run by rco.lang.engine.

/* */ comments only (`//` is text, as in url(http://...)); strings end at a newline;
` is no quote.
"""
from __future__ import annotations

from rco.lang.lexkit import Lexer

LEXER = Lexer("css", line_comment=False, no_quote="`", one_line=True)
