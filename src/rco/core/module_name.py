"""Path-to-dotted module names, and an optional `module: name` file header.

Card 1392: every Node carries a `module`. The default is the file path as a
dotted name (the same rule Python already used). A first comment line of
the form `module: <name>` overrides it. The concept classifier, when it
works, will fill in when no header is present.
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import PurePosixPath

from rco.core.model import Node

__all__ = [
    "file_module",
    "header_module",
    "leading_comment",
    "module_name",
    "stamp_module",
]

_HEADER = re.compile(r"^module:\s*(\S(?:.*\S)?)$")


def module_name(path: str) -> str:
    """Dotted name of a source path: strip `src/` and a trailing `__init__`."""
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or "."


def header_module(line: str) -> str | None:
    """The name in a `module: <name>` comment line, or None."""
    m = _HEADER.fullmatch(line.strip())
    return m.group(1) if m else None


def leading_comment(text: str) -> str:
    """First comment line before any code; a leading shebang is skipped.

    Understands `#`, `//`, `--`, and `/* ... */`. Language scanners that
    already know their comments (header_doc) should pass that line to
    file_module instead.
    """
    i = 0
    if text.startswith("#!"):
        nl = text.find("\n")
        if nl < 0:
            return ""
        i = nl + 1
    s, j, n = text[i:], 0, len(text) - i
    while j < n and s[j] in " \t\r\n":
        j += 1
    if j >= n:
        return ""
    if s.startswith(("#", "//", "--"), j):
        nl = s.find("\n", j)
        line = s[j:] if nl < 0 else s[j:nl]
        if line.startswith("//"):
            return line[2:].strip()
        if line.startswith("--"):
            return line[2:].strip()
        return line[1:].strip()
    if s.startswith("/*", j):
        end = s.find("*/", j + 2)
        body = s[j + 2:] if end < 0 else s[j + 2:end]
        for raw in body.splitlines():
            line = raw.strip().lstrip("*").strip()
            if line:
                return line
        return ""
    return ""


def file_module(path: str, header_line: str = "") -> str:
    """Header override, or the path-to-dotted default."""
    return header_module(header_line) or module_name(path)


def stamp_module(nodes: list[Node], module: str) -> list[Node]:
    """Set `module` on every node in the trees."""
    def go(n: Node) -> Node:
        return replace(n, module=module, children=tuple(go(c) for c in n.children))
    return [go(n) for n in nodes]
