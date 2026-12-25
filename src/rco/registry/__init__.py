"""Pick the algorithm for a file by repo type and language (cards 1372, 1378).

A small fixed table keyed by (repo type, language) holds one rco.lang.spec
Language per key; a command asks `pick` for the spec and calls the algorithm
it needs, so no command branches on a language name. The key comes only
from the file's path (its suffix) and the repo type, and `repo_type` reads
only repo content, so the pick is deterministic. Today every repo is of type
"any" and each language has one entry: the algorithms rco always ran.

The table is a base spec with per-language overrides. is_test is patterns.
extract.py and edges.py stay in the language folder.

Adding a language: start from `lang/go/` and see `lang/__init__.py`.
"""

from __future__ import annotations

from rco.registry.test_envs import (
    _SLASH3,
    DOC_STYLES,
    _no_calls,
    PY_ENV,
    JVM_ENV,
    CSHARP_ENV,
    GO_RUNTIME,
    RUST_RUNTIME,
    COBOL_ENV,
    JS_DECLS,
    C_ENV,
)
from rco.registry.specs import _SPECS
from rco.registry.lookup import (
    ANY,
    LANGUAGES,
    LANG_OF,
    _TABLE,
    _NAMED,
    _ANY_NAMED,
    DOTTED,
    NOCASE_EXTS,
    SIDE_FILES,
    lang_of,
    doc_comment_blocks,
    is_doc_comment_path,
    is_dotted,
    dotted_index,
    package_of,
    drop_dotted_ext,
    nocase,
    side_file,
    entry_points,
    repo_type,
    pick,
)

__all__ = [
    "ANY",
    "_SLASH3",
    "DOC_STYLES",
    "_no_calls",
    "PY_ENV",
    "JVM_ENV",
    "CSHARP_ENV",
    "GO_RUNTIME",
    "RUST_RUNTIME",
    "COBOL_ENV",
    "JS_DECLS",
    "C_ENV",
    "_SPECS",
    "LANGUAGES",
    "LANG_OF",
    "_TABLE",
    "_NAMED",
    "_ANY_NAMED",
    "DOTTED",
    "NOCASE_EXTS",
    "SIDE_FILES",
    "lang_of",
    "doc_comment_blocks",
    "is_doc_comment_path",
    "is_dotted",
    "dotted_index",
    "package_of",
    "drop_dotted_ext",
    "nocase",
    "side_file",
    "entry_points",
    "repo_type",
    "pick",
]
