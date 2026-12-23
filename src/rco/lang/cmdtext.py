"""Small text helpers the command, flag and route extractors of several languages share.

Each works on a scanned code mask (strings kept, comments blanked): the names
in quotes, a comma list that respects brackets and quotes, a kebab-case
name, and the path of a route.
"""
from __future__ import annotations

import re

from rco.core.model import Kind, Node

STR = re.compile(r"\"((?:\\.|[^\"\\])*)\"|'((?:\\.|[^'\\])*)'")
VERBS = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "delete": "DELETE",
         "head": "HEAD", "options": "OPTIONS", "any": "ANY", "all": "ANY"}


def strings(text: str) -> list[str]:
    """The contents of the quoted strings in text, in order."""
    return [m.group(1) if m.group(1) is not None else m.group(2) for m in STR.finditer(text)]


def split_commas(text: str) -> list[str]:
    """text cut at the commas that sit outside brackets and quotes, each part stripped."""
    parts: list[str] = []
    depth, last, quote = 0, 0, ""
    for i, ch in enumerate(text):
        if quote:
            if ch == quote and text[i - 1] != "\\":
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "([{<" and not (ch == "<" and not text[i + 1:i + 2].isalpha()):
            depth += 1
        elif ch in ")]}>" and not (ch == ">" and depth == 0):
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(text[last:i].strip())
            last = i + 1
    tail = text[last:].strip()
    if tail:
        parts.append(tail)
    return parts


def kebab(name: str) -> str:
    """HelpCommand -> help-command; snake_case -> snake-case."""
    return re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name).replace("_", "-").lower()


def join_path(*parts: str) -> str:
    """Route path parts joined with single slashes and a leading slash."""
    segs = [p.strip("/") for p in parts if p and p.strip("/")]
    return "/" + "/".join(segs)


def route(verb: str, path: str) -> Node:
    return Node(Kind.ROUTE, f"{verb.upper()} {path}")


def unique(nodes: list[Node]) -> list[Node]:
    """nodes without a second node of the same kind and name."""
    seen: set[tuple[Kind, str]] = set()
    out: list[Node] = []
    for n in nodes:
        if (n.kind, n.name) not in seen:
            seen.add((n.kind, n.name))
            out.append(n)
    return out
