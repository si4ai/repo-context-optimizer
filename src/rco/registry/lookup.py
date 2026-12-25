from __future__ import annotations

import fnmatch
import re
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Iterable, Mapping, Sequence
from rco.lang.doccomments import DocStyle, blocks as doc_blocks
from rco.lang.spec import Language, TestEnv, TestPatterns

from .specs import _SPECS

ANY = "any"  # the repo type every repo has today


LANGUAGES: tuple[Language, ...] = tuple(sorted(_SPECS, key=lambda x: x.name))


LANG_OF: dict[str, str] = {e: lang.name for lang in LANGUAGES for e in lang.exts}


_TABLE: dict[tuple[str, str], Language] = {(ANY, lang.name): lang for lang in LANGUAGES}


# file name globs, checked before the suffix; one regex so a path that matches none costs one match
_NAMED: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(fnmatch.translate(g)), lang.name) for lang in LANGUAGES for g in lang.names)


_ANY_NAMED = re.compile("|".join(rx.pattern for rx, _ in _NAMED) or r"(?!)")


# the language whose names resolve by dotted module path (its PYMODULE nodes carry no lang attr)
DOTTED: Language = next(lang for lang in LANGUAGES if lang.dotted)


NOCASE_EXTS: tuple[str, ...] = tuple(e for lang in LANGUAGES for e in lang.nocase_exts)


SIDE_FILES: frozenset[str] = frozenset(f for lang in LANGUAGES for f in lang.side_files)


@lru_cache(maxsize=None)  # pure in path; a plan asks about the same few thousand paths 100k times
def lang_of(path: str) -> str:
    """The language id of a path by its file name, then its suffix; "" for a file rco reads no code in."""
    name = path.rsplit("/", 1)[-1]
    if _ANY_NAMED.match(name):
        return next(lang for rx, lang in _NAMED if rx.match(name))
    return LANG_OF.get(PurePosixPath(path).suffix, "")


def doc_comment_blocks(path: str, text: str) -> list[tuple[int, int, str]]:
    """The doc comment blocks of a source file as (first line, last line, text); none for a
    language with no doc comment style."""
    name = lang_of(path)
    spec = _TABLE.get((ANY, name))
    if spec is None or spec.doc_comments is None:
        return _extra_doc_blocks(path, text, name)
    return doc_blocks(text, name, spec.doc_comments)


def is_doc_comment_path(path: str) -> bool:
    """A source file whose doc comments rco.core.doclinks reads."""
    name = lang_of(path)
    spec = _TABLE.get((ANY, name))
    if spec is not None and spec.doc_comments is not None:
        return True
    return name in ("pyi", "proto", "graphql", "sfc")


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


def _extra_doc_blocks(path: str, text: str, name: str) -> list[tuple[int, int, str]]:
    """Doc blocks of stub, schema and component files whose language has no comment style.

    `.pyi` stubs document with Python docstrings, `.proto` with `//` and `/* */`, GraphQL
    with `#` comments and description strings, and Vue, Svelte and Astro with the JSDoc
    comments of their script blocks. Only the backtick names inside are read later.
    """
    low = path.lower()
    if name == "pyi" or low.endswith(".pyi"):
        return _pyi_docstrings(text)
    if name == "proto":
        return doc_blocks(text, "proto", DocStyle(("//",), ("/*",)))
    if name == "graphql":
        return _graphql_docs(text)
    if name == "sfc":
        from rco.lang.sfc.blocks import script_part
        script, _ts = script_part(path, text)
        return doc_blocks(script, "js", DocStyle(block=("/**",)))
    return []


def _pyi_docstrings(text: str) -> list[tuple[int, int, str]]:
    import ast
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    out: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                and isinstance(body[0].value.value, str):
            c = body[0].value
            out.append((c.lineno, c.end_lineno or c.lineno, c.value))
    return sorted(out)


def _graphql_docs(text: str) -> list[tuple[int, int, str]]:
    import re
    out: list[tuple[int, int, str]] = []
    for m in re.finditer(r'(?m)^[ \t]*"""[\s\S]*?"""|^[ \t]*"[^"\n]*"[ \t]*$|^[ \t]*#(?!import\b).*$', text):
        raw = m.group(0).strip()
        if raw.startswith('"""'):
            body = raw[3:-3]
        elif raw.startswith('"'):
            body = raw[1:-1]
        else:
            body = raw[1:]
        first = text.count("\n", 0, m.start()) + 1
        out.append((first, first + raw.count("\n"), body.strip()))
    return out
