"""Value types, limits and literal rendering for the argparse-style CLI interpreter."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field

from rco.core import textio
from rco.core.model import Node

SIG_KEYS = ("action", "choices", "metavar", "nargs", "required", "type")
DEFAULT_MAX = 40      # a default longer than this, or not a literal, becomes ...
EXPR_MAX = 80         # a non-literal sig value longer than this becomes ...
LOOP_MAX = 256        # iterations unrolled per loop
DEPTH_MAX = 32        # nested helper calls
STEP_MAX = 200_000    # statements interpreted per file


class _Unknown:
    __slots__ = ()

    def __repr__(self) -> str:
        return "?"


U = _Unknown()


@dataclass(frozen=True)
class _P:
    """A parser, or an argument group of it: both add flags to `path`."""
    path: str


@dataclass(frozen=True)
class _S:
    """The subparsers action of the parser at `path`."""
    path: str


@dataclass(frozen=True)
class _Choices:
    """`_S.choices`: the subcommands of `path` known so far."""
    path: str


@dataclass(frozen=True)
class _A:
    """One option or positional action of the parser at `path` (opaque)."""
    path: str
    name: str


@dataclass(frozen=True)
class _Fn:
    node: ast.FunctionDef | ast.AsyncFunctionDef
    env: "_Env"


@dataclass(frozen=True)
class _Ret:
    value: object


@dataclass
class _Cmd:
    doc: str = ""
    dynamic: bool = False
    flags: list[Node] = field(default_factory=list)
    subs: list[str] = field(default_factory=list)
    parent_only: bool = False


class _Budget(Exception):
    pass


class _Env:
    __slots__ = ("vars", "parent")

    def __init__(self, parent: "_Env | None" = None):
        self.vars: dict[str, object] = {}
        self.parent = parent

    def get(self, name: str) -> object:
        e: _Env | None = self
        while e is not None:
            if name in e.vars:
                return e.vars[name]
            e = e.parent
        return U

    def set(self, name: str, v: object) -> None:
        self.vars[name] = v


_LITERAL_TYPES = (str, int, float, bool, type(None))


def _known(v: object) -> bool:
    if isinstance(v, _LITERAL_TYPES):
        return True
    if isinstance(v, tuple):
        return all(_known(x) for x in v)
    if isinstance(v, dict):
        return all(_known(k) and _known(x) for k, x in v.items())
    if isinstance(v, frozenset):
        return all(_known(x) for x in v)
    return False


def _first_line(v: object) -> str:
    if not isinstance(v, str):
        return ""
    for line in v.strip().splitlines():
        return line.strip()
    return ""


def _dotted(e: ast.AST) -> str | None:
    if isinstance(e, ast.Name):
        return e.id
    if isinstance(e, ast.Attribute):
        base = _dotted(e.value)
        return None if base is None else f"{base}.{e.attr}"
    return None


def _render_default(v: object, expr: ast.AST) -> str:
    try:  # a literal in the source keeps its own spelling ([] stays a list)
        v = ast.literal_eval(expr)
        s = repr(v) if not isinstance(v, (set, dict)) else "..."
        return s if len(s) <= DEFAULT_MAX else "..."
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        pass
    if _known(v) and not isinstance(v, (dict, frozenset)):
        s = repr(v)
        if len(s) <= DEFAULT_MAX:
            return s
    return "..."


def _render_sig(v: object, expr: ast.AST) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, tuple) and all(isinstance(x, _LITERAL_TYPES) for x in v):
        return textio.json_text(list(v), ensure_ascii=False, separators=(",", ":"))
    if isinstance(v, _LITERAL_TYPES):
        return repr(v)
    s = ast.unparse(expr)
    return s if len(s) <= EXPR_MAX else "..."
