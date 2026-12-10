"""CLI commands and flags for Go cobra programs (card 1459; tree-contract section 6).

Read from one file, nothing run. Each `cobra.Command{...}` literal is a
COMMAND named by its full path (`app serve`): the first word of `Use`, with
`Short` as its doc. `PARENT.AddCommand(A, B)` nests commands; a parent may be
a variable or a call to a function in the file that returns the command. A
parent this file does not define (often the root in another file of the
package) appears as `{name}` and sets `dynamic=1`, as the Python extractor does.
Flags come from `X.Flags().Kind[Var][P](...)` and `X.PersistentFlags()...`:
the first string argument is the name (`--port`), the P form's second is the
shorthand, and the sig is `type=KIND`. Test files are skipped.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import Scan, match_brace, match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_LIT = re.compile(r"(?:&\s*|(?<![\w*.]))cobra\.Command\s*\{")  # not the `*cobra.Command {` of a func
_BIND = re.compile(r"(\w+)\s*(?::=|=)\s*$")
_FUNC = re.compile(r"\bfunc\s+(\w+)\s*\(")
_ADD = re.compile(r"(\w+(?:\(\s*\))?)\s*\.\s*AddCommand\s*\(")
_FLAG = re.compile(r"(\w+)\s*\.\s*(Persistent)?Flags\s*\(\s*\)\s*\.\s*([A-Z]\w*?)(Var)?(P)?\s*\(")
_FIELD = re.compile(r"\b(Use|Short)\s*:\s*\"((?:[^\"\\]|\\.)*)\"")
_STR = re.compile(r"\"((?:[^\"\\]|\\.)*)\"")


def _funcs(s: Scan) -> list[tuple[str, int, int]]:
    """(name, body start, body end) of each top-level func."""
    out = []
    for m in _FUNC.finditer(s.code):
        if s.depth_at(m.start()) != 0:
            continue
        o = s.code.find("{", match_paren(s.code, m.end() - 1))
        if o >= 0:
            out.append((m.group(1), o, match_brace(s.code, o)))
    return out


def _owner(funcs: list[tuple[str, int, int]], at: int) -> str:
    return next((n for n, lo, hi in funcs if lo < at < hi), "")


def _args(s: Scan, open_paren: int) -> list[str]:
    """The top-level comma-separated argument texts of the call whose ( is at open_paren."""
    close = match_paren(s.code, open_paren)
    out, start, d = [], open_paren + 1, 0
    for j in range(open_paren + 1, close):
        ch = s.code[j]
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d -= 1
        elif ch == "," and d == 0:
            out.append(s.nc[start:j].strip())
            start = j + 1
    tail = s.nc[start:close].strip()
    return out + ([tail] if tail else [])


class _Cmd:
    __slots__ = ("name", "doc", "flags", "parent", "at")

    def __init__(self, name: str, doc: str, at: int) -> None:
        self.name, self.doc, self.at = name, doc, at
        self.flags: list[Node] = []
        self.parent: _Cmd | str = ""  # a command here, "{name}" for one this file does not define


def _commands(s: Scan) -> list[Node]:
    funcs = _funcs(s)
    cmds: dict[str, _Cmd] = {}  # var or "fn()" -> command
    order: list[_Cmd] = []
    for m in _LIT.finditer(s.code):
        close = match_brace(s.code, m.end() - 1)
        body = s.nc[m.end():close]
        fields = {k: v for k, v in _FIELD.findall(body)}
        use = fields.get("Use", "").split()
        c = _Cmd(use[0] if use else "{Use}", fields.get("Short", ""), m.start())
        order.append(c)
        line = s.code[s.code.rfind("\n", 0, m.start()) + 1:m.start()]
        b = _BIND.search(line)
        fn = _owner(funcs, m.start())
        if b:
            cmds[b.group(1) if not fn or s.depth_at(m.start()) == 0 else f"{fn}.{b.group(1)}"] = c
        if fn:
            cmds.setdefault(f"{fn}()", c)  # a constructor: its first command is what it returns

    def find(ref: str, at: int) -> _Cmd | None:
        ref = re.sub(r"\s+", "", ref)
        fn = _owner(funcs, at)
        return cmds.get(f"{fn}.{ref}") or cmds.get(ref)

    for m in _ADD.finditer(s.code):
        parent = find(m.group(1), m.start())
        for arg in _args(s, m.end() - 1):
            child = find(arg, m.start())
            if child is not None and child is not parent:
                child.parent = parent or "{" + re.sub(r"\s+", "", m.group(1)) + "}"
    for m in _FLAG.finditer(s.code):
        owner = find(m.group(1), m.start())
        args = _args(s, m.end() - 1)
        strs = [a for a in args if _STR.fullmatch(a)]
        if owner is None or not strs:
            continue
        name = _STR.fullmatch(strs[0]).group(1)
        attrs = []
        if m.group(5) and len(strs) > 1 and _STR.fullmatch(strs[1]).group(1):
            attrs.append(("short", "-" + _STR.fullmatch(strs[1]).group(1)))
        if m.group(2):
            attrs.append(("persistent", "1"))
        owner.flags.append(Node(Kind.FLAG, "--" + name, sig=f"type={m.group(3).lower()}",
                                attrs=tuple(attrs)))

    def path(c: _Cmd, seen: frozenset = frozenset()) -> tuple[str, bool]:
        p = c.parent
        if isinstance(p, _Cmd) and id(p) not in seen:
            head, dyn = path(p, seen | {id(c)})
            return f"{head} {c.name}", dyn
        if isinstance(p, str) and p:
            return f"{p} {c.name}", True
        return c.name, c.name.startswith("{")

    out = []
    for c in order:
        full, dyn = path(c)
        attrs = (("dynamic", "1"),) if dyn else ()
        out.append(Node(Kind.COMMAND, full, doc=c.doc, attrs=attrs,
                        children=tuple(sorted(c.flags, key=lambda n: n.name))))
    return out


class GoCliExtractor:
    name: ClassVar[str] = "gocli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".go") and not path.endswith("_test.go")

    def extract(self, src: SourceFile) -> list[Node]:
        if b"cobra.Command" not in src.data:
            return []
        try:
            s = scan(textio.decode_outside(src.data), "go")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                    for n in _commands(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
