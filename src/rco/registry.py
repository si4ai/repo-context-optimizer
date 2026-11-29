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
from typing import Iterable, Mapping, Sequence

from rco.lang import csharp, go, java, js, kotlin, php, python, rust, sh, swift
from rco.lang.spec import Language

ANY = "any"  # the repo type every repo has today

LANGUAGES: tuple[Language, ...] = tuple(sorted(
    (m.LANGUAGE for m in (csharp, go, java, js, kotlin, php, python, rust, sh, swift)), key=lambda x: x.name))
LANG_OF: dict[str, str] = {e: lang.name for lang in LANGUAGES for e in lang.exts}
_TABLE: dict[tuple[str, str], Language] = {(ANY, lang.name): lang for lang in LANGUAGES}


# the language whose names resolve by dotted module path (its PYMODULE nodes carry no lang attr)
DOTTED: Language = next(lang for lang in LANGUAGES if lang.dotted)
NOCASE_EXTS: tuple[str, ...] = tuple(e for lang in LANGUAGES for e in lang.nocase_exts)
SIDE_FILES: frozenset[str] = frozenset(f for lang in LANGUAGES for f in lang.side_files)


def lang_of(path: str) -> str:
    """The language id of a path by its suffix; "" for a file rco reads no code in."""
    return LANG_OF.get(PurePosixPath(path).suffix, "")


def is_dotted(path: str) -> bool:
    """A file whose imports and references resolve by dotted module path."""
    return lang_of(path) == DOTTED.name


def dotted_index(paths: Sequence[str]) -> dict[str, str]:
    """Dotted module name -> repo path, over the dotted-language files among paths."""
    return DOTTED.module_index(paths)


def package_of(path: str) -> list[str]:
    """The package a dotted-language file's relative imports start in."""
    return DOTTED.package_of(path)


def drop_dotted_ext(name: str) -> str:
    """name without a dotted language's file suffix at its end."""
    for e in DOTTED.exts:
        name = name.removesuffix(e)
    return name


def nocase(path: str) -> bool:
    """Names in this file match without case (PowerShell)."""
    return path.lower().endswith(NOCASE_EXTS)


def side_file(path: str) -> bool:
    """A repo file outside the code that a language's entry point rule reads."""
    return path in SIDE_FILES


def entry_points(paths: Sequence[str], sources: Mapping[str, bytes],
                 owner: Mapping[str, str]) -> dict[str, set[str]]:
    """Module id -> entry point names, from every language's entry point rule."""
    out: dict[str, set[str]] = {}
    for lang in LANGUAGES:
        if lang.entry_points is not None:
            for mod, names in lang.entry_points(paths, sources, owner).items():
                out.setdefault(mod, set()).update(names)
    return out


def repo_type(paths: Iterable[str] = ()) -> str:
    """The repo type from repo content; one type ("any") until a second algorithm exists."""
    return ANY


def pick(lang: str, kind: str = ANY) -> Language:
    """The Language spec for a language in a repo of this type; the "any" entry otherwise."""
    return _TABLE.get((kind, lang)) or _TABLE[(ANY, lang)]
