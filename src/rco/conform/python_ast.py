"""PythonAstAdapter: Python code extraction for static mapping, bypass scanning and fingerprints.

reads Python with the standard ast module. anchors are the definitions (functions,
classes, methods as Class.method) and module-level assignments. state writes are
SQL writes to a declared state store found in string literals (docstrings and
other bare string statements excluded), and assignments to an attribute
that is a declared store. the fingerprint is a hash of the parsed syntax tree
with docstrings dropped, so whitespace, comments, quote style and docstring
edits do not change it, while any logic edit does.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from rco.conform.adapters import CodeAnchor
from rco.conform.sql_writes import sql_writes
from rco.core import reader, textio


def parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(textio.decode_outside(reader.read_file(path)), filename=str(path))
    except (SyntaxError, ValueError):
        return None


def _docstring_ids(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            out.add(id(node.value))
    return out


def drop_docstrings(tree: ast.Module) -> ast.Module:
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return tree


class _Walk(ast.NodeVisitor):
    """definitions, enum members, guards and writes, each with its enclosing symbol."""

    def __init__(self, rel: str, stores: tuple[str, ...], states: tuple[str, ...]) -> None:
        self.rel = rel
        self.stores = stores
        self.states = {s.lower() for s in states}
        self.stack: list[str] = []
        self.anchors: list[CodeAnchor] = []
        self.writes: list[CodeAnchor] = []
        self.enums: list[tuple[str, str, int]] = []  # (member, symbol, line)
        self.guards: list[tuple[str, str, int]] = []  # (state, symbol, line)
        self.docs: set[int] = set()

    def symbol(self) -> str:
        return ".".join(self.stack) or "<module>"

    def _enter(self, node: ast.AST, name: str) -> None:
        self.stack.append(name)
        self.anchors.append(CodeAnchor(self.rel, ".".join(self.stack), getattr(node, "lineno", 0)))
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._enter(node, node.name)

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        bases = {b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""
                 for b in node.bases}
        if any(b.endswith("Enum") for b in bases):
            members = []
            for stmt in node.body:
                target = None
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    target = stmt.targets[0].id
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    target = stmt.target.id
                if target and not target.startswith("_"):
                    members.append(target)
            values = {m.lower() for m in members}
            if self.states and values & self.states:
                for stmt in node.body:
                    target = None
                    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
                            and isinstance(stmt.targets[0], ast.Name):
                        target = stmt.targets[0].id
                    elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                        target = stmt.target.id
                    if target and not target.startswith("_"):
                        self.enums.append((target, node.name, stmt.lineno))
        self._enter(node, node.name)

    def visit_Assign(self, node: ast.Assign) -> None:
        if not self.stack:
            for t in node.targets:
                if isinstance(t, ast.Name):
                    self.anchors.append(CodeAnchor(self.rel, t.id, node.lineno))
        self._assignment(node.targets, node.lineno)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if not self.stack and isinstance(node.target, ast.Name):
            self.anchors.append(CodeAnchor(self.rel, node.target.id, node.lineno))
        self._assignment([node.target], node.lineno)
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._assignment([node.target], node.lineno)
        self.generic_visit(node)

    def _assignment(self, targets: list[ast.expr], line: int) -> None:
        stores = {s.lower() for s in self.stores}
        for t in targets:
            # a local variable that shares a store's name is not a write to the store
            name = t.attr if isinstance(t, ast.Attribute) else ""
            if name and name.lower() in stores:
                self.writes.append(CodeAnchor(self.rel, self.symbol(), line))

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and id(node) not in self.docs and len(node.value) > 6:
            for off in sql_writes(node.value, self.stores):
                line = node.lineno + node.value.count("\n", 0, off)
                self.writes.append(CodeAnchor(self.rel, self.symbol(), line))

    def _test(self, test: ast.expr, line: int) -> None:
        if not self.states:
            return
        for sub in ast.walk(test):
            token = ""
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                token = sub.value
            elif isinstance(sub, ast.Attribute):
                token = sub.attr
            elif isinstance(sub, ast.Name):
                token = sub.id
            if token and token.lower() in self.states:
                self.guards.append((token, self.symbol(), line))
                return

    def visit_If(self, node: ast.If) -> None:
        self._test(node.test, node.lineno)
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        self._test(node.test, node.lineno)
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self._test(node.test, node.lineno)
        self.generic_visit(node)

    def visit_Match(self, node: ast.Match) -> None:
        self._test(node.subject, node.lineno)
        self.generic_visit(node)




class PythonAstAdapter:
    """CodeAdapter for Python."""

    language = "python"

    def anchors(self, path: Path) -> list[CodeAnchor]:
        return self.facts(path, (), ())[0]

    def state_writes(self, path: Path, stores: tuple[str, ...]) -> list[CodeAnchor]:
        return self.facts(path, stores, ())[1]

    def facts(self, path: Path, stores: tuple[str, ...], states: tuple[str, ...], rel: str = "") \
            -> tuple[list[CodeAnchor], list[CodeAnchor], list[tuple[str, str, int]], list[tuple[str, str, int]]]:
        """(anchors, state writes, enum members, guards)."""
        tree = parse(path)
        if tree is None:
            return [], [], [], []
        walk = _Walk(rel or path.name, stores, states)
        walk.docs = _docstring_ids(tree)
        walk.visit(tree)
        writes = sorted(set(walk.writes), key=lambda a: (a.line, a.symbol))
        return walk.anchors, writes, walk.enums, walk.guards

    def fingerprint(self, path: Path) -> str:
        tree = parse(path)
        if tree is None:
            data = reader.read_file(path)
        else:
            data = textio.encode_outside(ast.dump(drop_docstrings(tree), annotate_fields=True,
                                                  include_attributes=False))
        return hashlib.sha256(data).hexdigest()
