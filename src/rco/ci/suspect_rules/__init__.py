"""The rule table behind `rco suspects` (card 1466): what is worth a second look.

A rule is one regex over one line of text, with a sign (1 to 11, SIGNS),
a confidence and a plain reason. It gives a candidate to review, never a
verdict: a hit means "look here", and no hit does not mean "safe".

Nothing here names a language. A rule reads text shapes that exist in many
languages (an eval call, a decode-then-run line, a reverse-shell string),
and a path-scoped rule names a file such as a package manifest or a
workflow, never a language id or a language suffix.

Confidence: high (rarely benign), medium (usually worth a look), low (shown
only with --min-confidence low), tag (never shown alone; a combo in
rco.ci.suspects reads it, such as decode plus run within a few lines).
"""

from __future__ import annotations

from .rule import SIGNS, CONF_ORDER, TAG, Rule
from .vetoes import (
    _QUOTED_WORD,
    _rx,
    _PLACEHOLDER,
    _not_placeholder,
    _quoted_word,
    _safe_deserialize,
    _DEF_LINE,
    _DEF_ANY,
    _PROSE_SYSTEM,
    _defines_or_prose_system,
    _defines_any,
    _prose_backdoor,
    _defines,
    _in_string,
    _TABLE_ESCAPES,
    _char_table,
    _TLS_SKIP,
    _DECODE,
    _SEND,
    _DOWNLOAD,
    _TOOL_FILE,
    _TOOL_FILE_QUOTED,
    _tool_as_file,
    _WORKFLOW,
    WORKFLOW,
    INSTRUCTION_PATH,
    TEXT_DOC_PATH,
    _CI_ANY,
)
from .supply_chain import DEP_FILES, LOCK_MANIFEST, VENDOR_DIR, POPULAR
from .coverage import (
    RULES,
    LEVELS,
    COVERAGE,
    LEGACY_OUT,
    coverage_of,
)
from .path_roles import (
    DECLARATIVE_ROLE,
    DOC_PATH,
    DATA_PATH,
    LOCK_PATH,
    TESTY_PATH,
)

__all__ = [
    "SIGNS",
    "CONF_ORDER",
    "TAG",
    "Rule",
    "_QUOTED_WORD",
    "_rx",
    "_PLACEHOLDER",
    "_not_placeholder",
    "_quoted_word",
    "_safe_deserialize",
    "_DEF_LINE",
    "_DEF_ANY",
    "_PROSE_SYSTEM",
    "_defines_or_prose_system",
    "_defines_any",
    "_prose_backdoor",
    "_defines",
    "_in_string",
    "_TABLE_ESCAPES",
    "_char_table",
    "_TLS_SKIP",
    "_DECODE",
    "_SEND",
    "_DOWNLOAD",
    "_TOOL_FILE",
    "_TOOL_FILE_QUOTED",
    "_tool_as_file",
    "_WORKFLOW",
    "WORKFLOW",
    "INSTRUCTION_PATH",
    "TEXT_DOC_PATH",
    "_CI_ANY",
    "RULES",
    "DEP_FILES",
    "LOCK_MANIFEST",
    "VENDOR_DIR",
    "POPULAR",
    "LEVELS",
    "COVERAGE",
    "LEGACY_OUT",
    "coverage_of",
    "DECLARATIVE_ROLE",
    "DOC_PATH",
    "DATA_PATH",
    "LOCK_PATH",
    "TESTY_PATH",
]
