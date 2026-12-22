"""Core data types and path normalization for doc-to-contract links."""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_CANDIDATES = 3
_PY = ".py"  # Python docstrings are read with ast; `ci/x.py` and `x.py` name one script command
_LINKED_KINDS = frozenset({"command", "flag", "route", "class", "function", "method"})
_CODE_KINDS = frozenset({"class", "function", "method"})


@dataclass(frozen=True, slots=True, order=True)
class Span:
    """A doc span: path from the work-tree root, first and last line (1-based, inclusive)."""
    path: str
    start: int
    end: int

    def label(self) -> str:
        return f"{self.path}:{self.start}-{self.end}"

    def to_obj(self) -> dict:
        return {"path": self.path, "start": self.start, "end": self.end}


@dataclass(frozen=True, slots=True)
class Mention:
    """One name written as code in a doc span."""
    raw: str                       # the token as written: `--dry-run`, `Foo.bar()`, `/users`
    span: Span
    words: tuple[str, ...] = ()    # plain words before the token in the same code chunk
    heading: tuple[str, ...] = ()  # plain words of the nearest heading's code
    fenced: bool = False           # inside a fenced block
    python: bool = False           # a Python fence or a docstring
    alone: bool = False            # the only token of its code chunk
    near: tuple[str, ...] = ()     # plain words of the earlier code chunks in the same span
    code: bool = False             # a fence in a programming language: bare names are code names


@dataclass(frozen=True, slots=True)
class Contract:
    """A linkable map node: kind, file path, qualname within the file, its lines when known."""
    kind: str
    path: str
    qn: str
    lines: tuple[int, int] | None = None
    attrs: tuple[tuple[str, str], ...] = ()

    @property
    def name(self) -> str:
        if self.kind in ("command", "flag"):
            return self.qn.rsplit(" ", 1)[-1]
        return self.qn.rsplit(".", 1)[-1]


@dataclass(frozen=True, slots=True)
class Link:
    contract: Contract
    mention: Mention


def norm(name: str) -> str:
    """The flag/command key: no leading dashes, no `-` or `_`, lower case."""
    return name.lstrip("-").replace("-", "").replace("_", "").lower()


def _word(w: str) -> str:
    """A command word as docs write it: `ci/queue_batch.py` and `queue_batch.py` are one."""
    return norm(w.rsplit("/", 1)[-1]) if w.endswith(_PY) else norm(w)


def is_doc_path(path: str) -> bool:
    """A README (any directory) or a Markdown file under a docs/ directory."""
    base = path.rsplit("/", 1)[-1].lower()
    if base.startswith("readme") and (base.endswith((".md", ".markdown")) or "." not in base):
        return True
    return ("/" + path).lower().find("/docs/") >= 0 and base.endswith((".md", ".markdown"))


_FLAG_TEXT_SUFFIX = (".md", ".markdown", ".1")
_COMPLETION_DIRS = frozenset({"complete", "completion", "completions"})


def _completion_path(path: str) -> bool:
    """A file in a completion directory (ripgrep's crates/core/flags/complete/rg.zsh)."""
    return any(p.lower() in _COMPLETION_DIRS for p in path.split("/")[:-1])


def is_flag_text_path(path: str) -> bool:
    """A file that can tell a user about a flag: Markdown, a file in a completion directory,
    a man page."""
    base = path.rsplit("/", 1)[-1].lower()
    return (base.endswith(_FLAG_TEXT_SUFFIX) or _completion_path(path)) and not _fixture(path)


def _fixture(path: str) -> bool:
    parts = path.split("/")[:-1]
    return any(p in ("tests", "test", "fixtures", "testdata", "spec") for p in parts)
