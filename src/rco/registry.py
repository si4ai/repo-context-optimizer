"""Pick the algorithm for a file by repo type and language (card 1372).

A small fixed table keyed by (repo type, language) holds one rco.lang.spec
Language per key; a command asks `pick` for the spec and calls the algorithm
it needs, so no command branches on a language name. The key comes only
from the file's path (its suffix) and the repo type, and `repo_type` reads
only repo content, so the pick is deterministic. Today every repo is of type
"any" and each language has one entry: the algorithms rco always ran.
"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Iterable

from rco.lang import csharp, go, java, js, kotlin, php, rust, sh
from rco.lang.spec import Language

ANY = "any"  # the repo type every repo has today

LANGUAGES: tuple[Language, ...] = tuple(sorted(
    (m.LANGUAGE for m in (csharp, go, java, js, kotlin, php, rust, sh)), key=lambda x: x.name))
LANG_OF: dict[str, str] = {e: lang.name for lang in LANGUAGES for e in lang.exts}
_TABLE: dict[tuple[str, str], Language] = {(ANY, lang.name): lang for lang in LANGUAGES}


def lang_of(path: str) -> str:
    """The language id of a path by its suffix; "" for Python and files rco reads no code in."""
    return LANG_OF.get(PurePosixPath(path).suffix, "")


def repo_type(paths: Iterable[str] = ()) -> str:
    """The repo type from repo content; one type ("any") until a second algorithm exists."""
    return ANY


def pick(lang: str, kind: str = ANY) -> Language:
    """The Language spec for a language in a repo of this type; the "any" entry otherwise."""
    return _TABLE.get((kind, lang)) or _TABLE[(ANY, lang)]
