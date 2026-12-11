"""Python code contracts via ast (tree-contract section 6).

Public classes, functions and methods with signatures, type hints and the
first docstring line; UPPER_CASE constants; annotated class fields; and
__all__. Bodies, imports and private names are dropped. Only top-level
statements of a module and of a public class are read, so a definition
under `if` or `try` is not part of the Tree.
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import PurePosixPath
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import is_public
from rco.core.module_name import file_module, leading_comment, module_name, stamp_module

DEFAULT_MAX = 40   # a default longer than this, or not a literal, becomes ...
VALUE_MAX = 80     # same for constant and field values


def _span(node: ast.AST) -> dict[str, int | None]:
    begin = getattr(node, "lineno", None)
    end = getattr(node, "end_lineno", None)
    return {
        "line_begin": None if begin is None else int(begin),
        "line_end": None if end is None else int(end),
    }


def _text_span(text: str) -> tuple[int | None, int | None]:
    if not text:
        return None, None
    end = text.count("\n") + (0 if text.endswith("\n") else 1)
    return 1, end


def first_doc_line(node) -> str:
    try:
        doc = ast.get_docstring(node, clean=True)
    except TypeError:
        return ""
    if not doc:
        return ""
    lines = doc.strip().splitlines()
    return lines[0].strip() if lines else ""


def _is_literal(node: ast.AST) -> bool:
    try:
        ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False
    return True


def literal_or_ellipsis(node: ast.AST | None, limit: int) -> str:
    if node is None:
        return ""
    if _is_literal(node):
        s = ast.unparse(node)
        if len(s) <= limit:
            return s
    return "..."


def _decorators(node) -> tuple[tuple[str, str], ...]:
    if not node.decorator_list:
        return ()
    return (("decorators", ", ".join(ast.unparse(d) for d in node.decorator_list)),)


def func_sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = copy.deepcopy(fn.args)
    args.defaults = [d if literal_or_ellipsis(d, DEFAULT_MAX) != "..." else ast.Constant(...)
                     for d in args.defaults]
    args.kw_defaults = [None if d is None
                        else (d if literal_or_ellipsis(d, DEFAULT_MAX) != "..." else ast.Constant(...))
                        for d in args.kw_defaults]
    sig = f"({ast.unparse(args)})"
    if fn.returns is not None:
        sig += f" -> {ast.unparse(fn.returns)}"
    tps = getattr(fn, "type_params", None)
    if tps:
        sig = "[" + ", ".join(ast.unparse(t) for t in tps) + "]" + sig
    return sig


def _func(fn, kind: Kind) -> Node:
    attrs = list(_decorators(fn))
    if isinstance(fn, ast.AsyncFunctionDef):
        attrs.append(("async", "1"))
    return Node(kind, fn.name, sig=func_sig(fn), doc=first_doc_line(fn),
                attrs=tuple(sorted(attrs)), **_span(fn))


ENUM_BASES = {"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum"}
STRUCT_BASES = {"NamedTuple", "TypedDict"}
STRUCT_DECORATORS = {"dataclass", "define", "frozen", "mutable", "s", "attrs"}


def _tail(node: ast.AST) -> str:
    """The last dotted name of a base or decorator: `enum.Enum` -> `Enum`, `dataclass(frozen=True)` -> `dataclass`."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _shape(cls: ast.ClassDef) -> str:
    """The type shape a class declares: enum, protocol or struct, else empty (a plain class)."""
    bases = {_tail(b) for b in cls.bases}
    if bases & ENUM_BASES:
        return "enum"
    if "Protocol" in bases:
        return "protocol"
    if bases & STRUCT_BASES or any(_tail(d) in STRUCT_DECORATORS for d in cls.decorator_list):
        return "struct"
    return ""


def _class(cls: ast.ClassDef) -> Node:
    bases = [ast.unparse(b) for b in cls.bases] + [ast.unparse(k) for k in cls.keywords]
    sig = f"({', '.join(bases)})" if bases else ""
    tps = getattr(cls, "type_params", None)
    if tps:
        sig = "[" + ", ".join(ast.unparse(t) for t in tps) + "]" + sig
    shape = _shape(cls)
    attrs = list(_decorators(cls))
    if shape:
        attrs.append(("kind", shape))
    return Node(Kind.CLASS, cls.name, sig=sig, doc=first_doc_line(cls), attrs=tuple(sorted(attrs)),
                children=tuple(_members(cls.body, in_class=True, enum=shape == "enum")), **_span(cls))


def _alias(name: str, value: ast.AST | None, st: ast.stmt) -> Node:
    return Node(Kind.CLASS, name, sig=f"= {ast.unparse(value)}" if value is not None else "",
                attrs=(("kind", "alias"),), **_span(st))


def _is_type_alias(st: ast.stmt) -> bool:
    return (isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)
            and _tail(st.annotation) == "TypeAlias")


def _assign_nodes(st: ast.Assign | ast.AnnAssign, in_class: bool, enum: bool = False) -> list[Node]:
    if _is_type_alias(st) and not in_class and is_public(st.target.id):
        return [_alias(st.target.id, st.value, st)]
    targets = st.targets if isinstance(st, ast.Assign) else [st.target]
    names = [t.id for t in targets if isinstance(t, ast.Name)]
    ann = ast.unparse(st.annotation) if isinstance(st, ast.AnnAssign) else ""
    out: list[Node] = []
    for name in names:
        if name == "__all__" and not in_class:
            out.append(Node(Kind.EXPORT, name, sig=_exports(st.value), **_span(st)))
        elif (name.isupper() or enum) and is_public(name):
            val = literal_or_ellipsis(st.value, VALUE_MAX)
            out.append(Node(Kind.CONSTANT, name, sig=ann,
                            attrs=(("value", val),) if val else (), **_span(st)))
        elif in_class and isinstance(st, ast.AnnAssign) and is_public(name):
            val = literal_or_ellipsis(st.value, VALUE_MAX)
            out.append(Node(Kind.FIELD, name, sig=ann,
                            attrs=(("value", val),) if val else (), **_span(st)))
    return out


def _exports(value: ast.AST | None) -> str:
    if isinstance(value, (ast.List, ast.Tuple)) and all(
            isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts):
        return json.dumps([e.value for e in value.elts])
    return "..."


def _members(stmts: list[ast.stmt], in_class: bool, enum: bool = False) -> list[Node]:
    out: list[Node] = []
    fkind = Kind.METHOD if in_class else Kind.FUNCTION
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if is_public(st.name):
                out.append(_func(st, fkind))
        elif isinstance(st, ast.ClassDef):
            if is_public(st.name):
                out.append(_class(st))
        elif isinstance(st, (ast.Assign, ast.AnnAssign)):
            out.extend(_assign_nodes(st, in_class, enum))
        elif isinstance(st, getattr(ast, "TypeAlias", ())) and not in_class and is_public(st.name.id):
            out.append(_alias(st.name.id, st.value, st))
    return out


class PythonExtractor:
    name: ClassVar[str] = "python"
    version: ClassVar[str] = "4"

    def claims(self, path: str) -> bool:
        return path.endswith(".py")

    def extract(self, src: SourceFile) -> list[Node]:
        text = textio.decode_outside(src.data, strip_bom=True)
        begin, end = _text_span(text)
        mod = file_module(src.path, leading_comment(text))
        try:
            tree = ast.parse(text, filename=src.path)
            end = getattr(tree, "end_lineno", None) or end
            return stamp_module([Node(Kind.PYMODULE, module_name(src.path), src.path,
                         doc=first_doc_line(tree),
                         children=tuple(_members(tree.body, in_class=False)),
                         line_begin=begin, line_end=end)], mod)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return stamp_module([Node(Kind.FILE, PurePosixPath(src.path).name, src.path,
                         attrs=(("error", "parse"),),
                         line_begin=begin, line_end=end)], mod)
