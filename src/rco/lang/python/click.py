"""CLI commands and flags for Click and Typer (tree-contract section 6).

Read from one file's ast, nothing imported or run. A `@click.command`,
`@click.group`, `@app.command` (when `app` is a Click group or a
`typer.Typer()`) or `@app.callback` is a COMMAND named by the first string
argument or, if none, the function name with `_` turned into `-`. A group
named `shop` with a subcommand `serve` is `shop serve`. `@click.option`
and `@click.argument`, and `typer.Option` / `typer.Argument` defaults, are
FLAG children. A file that names none of Click, Typer or those decorators
gives no nodes. Test files are not special: a test that builds a parser
still shows it, as the argparse extractor does.
"""
from __future__ import annotations

import ast
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile


def _str(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _call_name(node.value) + "." + node.attr if _call_name(node.value) else node.attr
    return ""


def _cmd_name(call: ast.Call, fn_name: str) -> str:
    for a in call.args:
        s = _str(a)
        if s:
            return s.split()[0]
    for k in call.keywords:
        if k.arg == "name":
            s = _str(k.value)
            if s:
                return s.split()[0]
    return fn_name.replace("_", "-")


def _flag_from_option(call: ast.Call, positional: bool) -> Node | None:
    names = [_str(a) for a in call.args]
    names = [n for n in names if n]
    long, short = "", ""
    for n in names:
        if n.startswith("--"):
            long = n.split()[0] if not positional else n
        elif n.startswith("-") and not n.startswith("--"):
            short = n.split()[0]
        elif not long and not n.startswith("-"):
            long = n if positional else "--" + n
    if positional and not long and names:
        long = names[0]
    if not long:
        return None
    typ = ""
    attrs: list[tuple[str, str]] = []
    if short:
        attrs.append(("short", short))
    for k in call.keywords:
        if k.arg == "is_flag" and isinstance(k.value, ast.Constant) and k.value.value:
            typ = "action=store_true"
        if k.arg == "type" and typ == "":
            typ = "type=" + (ast.unparse(k.value) if hasattr(ast, "unparse") else "")
    return Node(Kind.FLAG, long if long.startswith("-") or positional else "--" + long,
                sig=typ, attrs=tuple(attrs))


def _is_click_ctor(call: ast.Call) -> str:
    """'group', 'typer', or ''."""
    n = _call_name(call.func)
    if n in ("click.group", "Group"):
        return "group"
    if n in ("typer.Typer", "Typer"):
        return "typer"
    return ""


def _groups(tree: ast.AST) -> dict[str, str]:
    """variable -> command-path prefix (the group or typer app name)."""
    out: dict[str, str] = {}
    body = tree.body if isinstance(tree, ast.Module) else []
    for st in body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name) \
                and isinstance(st.value, ast.Call) and _is_click_ctor(st.value):
            shown = ""
            for k in st.value.keywords:
                if k.arg == "name" and _str(k.value):
                    shown = _str(k.value) or ""
            out[st.targets[0].id] = shown
        if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in st.decorator_list:
            got = _decorator_call(d)
            if not got:
                continue
            n, call = got
            if n in ("click.group", "group"):
                out[st.name] = _cmd_name(call, st.name)
    return out


def _decorator_call(d: ast.AST) -> tuple[str, ast.Call] | None:
    if isinstance(d, ast.Call):
        return _call_name(d.func), d
    if isinstance(d, (ast.Name, ast.Attribute)):
        return _call_name(d), ast.Call(d, [], [])
    return None


def _flags_from_fn(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Node]:
    out: list[Node] = []
    for d in fn.decorator_list:
        got = _decorator_call(d)
        if not got:
            continue
        n, call = got
        if n in ("click.option", "option") or n.endswith(".option"):
            f = _flag_from_option(call, positional=False)
            if f:
                out.append(f)
        elif n in ("click.argument", "argument") or n.endswith(".argument"):
            f = _flag_from_option(call, positional=True)
            if f:
                out.append(f)
    # typer: defaults typer.Option / typer.Argument
    args = list(fn.args.args) + list(fn.args.kwonlyargs)
    defaults = [None] * (len(fn.args.args) - len(fn.args.defaults)) + list(fn.args.defaults)
    defaults += list(fn.args.kw_defaults)
    for a, d in zip(args, defaults + [None] * 8):
        if not isinstance(d, ast.Call):
            continue
        n = _call_name(d.func)
        if n in ("typer.Option", "Option"):
            f = _flag_from_option(d, positional=False)
            if f is None and a.arg not in ("self", "ctx"):
                f = Node(Kind.FLAG, "--" + a.arg.replace("_", "-"))
            if f:
                out.append(f)
        elif n in ("typer.Argument", "Argument"):
            out.append(Node(Kind.FLAG, a.arg.replace("_", "-")))
    return out


def _command_kind(name: str, groups: dict[str, str]) -> str | None:
    """'command', 'group', or None (not a command decorator)."""
    if name in ("click.command", "click.group", "command", "group"):
        return "group" if name.endswith("group") else "command"
    if "." in name:
        head, _, tail = name.rpartition(".")
        if tail in ("command", "callback") and head in groups:
            return "command"
        if tail == "group" and head in ("click",) or (tail == "group"):
            return "group"
    return None


def commands(tree: ast.AST) -> list[Node]:
    groups = _groups(tree)
    out: list[Node] = []
    for st in tree.body if isinstance(tree, ast.Module) else []:
        if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        kind = None
        call = None
        owner = ""
        for d in st.decorator_list:
            got = _decorator_call(d)
            if not got:
                continue
            n, c = got
            k = _command_kind(n, groups)
            if k:
                kind, call = k, c
                if "." in n and n.split(".")[0] in groups:
                    owner = groups[n.split(".")[0]]
        if not kind or call is None:
            continue
        name = _cmd_name(call, st.name)
        full = f"{owner} {name}".strip() if owner else name
        doc = ast.get_docstring(st) or ""
        if doc:
            doc = doc.strip().splitlines()[0].strip()
        flags = _flags_from_fn(st)
        seen: set[str] = set()
        uniq = []
        for f in flags:
            if f.name not in seen:
                seen.add(f.name)
                uniq.append(f)
        out.append(Node(Kind.COMMAND, full, doc=doc, children=tuple(uniq)))
    return out


class ClickExtractor:
    name: ClassVar[str] = "click"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".py")

    def extract(self, src: SourceFile) -> list[Node]:
        data = src.data
        if not any(k in data for k in (b"click", b"typer", b"Typer", b"Option", b"Argument")):
            return []
        try:
            tree = ast.parse(textio.decode_outside(src.data), filename=src.path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        try:
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                    for n in commands(tree)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
