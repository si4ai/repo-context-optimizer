"""Code contract for Ruby (rco.lang.common has the shape). Public means not private.

The masks and the `end`-keyword blocks come from rco.lang.engine (scan with
"ruby", ruby_blocks). Each class or module is one CLASS node (kind class or
module) named by its full constant path (`A::B::C`), in source order, with
its own methods, constants and attributes; a module that only holds other
classes or modules (a namespace) adds no node of its own. In a class or
module body: `def name` and `def self.name` (also inside `class << self`),
`attr_reader` / `attr_writer` / `attr_accessor`, `alias` / `alias_method`,
and `NAME = value`. `private` and `protected` with no arguments hide (private)
or keep (protected) the rest of the body; `private def x`, `private :x, :y`,
`private_class_method` and `private_constant` hide what they name. At the
top level, `def` is a FUNCTION. Bodies are dropped; an unparsed file still
shows by its path.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import ClassVar

from rco.lang.common import _container, _text, _value
from rco.lang.engine import Scan, doc_before, line_starts, match_paren, norm, ruby_blocks, scan
from rco.core.model import Kind, Node, SourceFile

RUBY_EXT = (".rb", ".rake")

_CONST_PATH = r"(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*"
_CLASS = re.compile(rf"class[ \t]+(?P<name>{_CONST_PATH})(?:[ \t]*<[ \t]*(?P<sup>[^;\n]+))?")
_MODULE = re.compile(rf"module[ \t]+(?P<name>{_CONST_PATH})")
_SINGLETON = re.compile(r"class[ \t]*<<[ \t]*self\b")
_OPS = r"\[\]=?|<=>|===?|=~|!=|!~|\+@|-@|\*\*|<<|>>|<=|>=|[+\-*/%<>~^&|!]"
_DEF = re.compile(rf"def[ \t]+(?P<self>(?:self|[A-Z]\w*)[ \t]*\.[ \t]*)?(?P<name>[A-Za-z_]\w*[?!]?(?:=(?=[ \t]*\())?|[A-Za-z_]\w*=(?![=~>])|{_OPS})")
_VIS = re.compile(r"(?P<vis>private|protected|public|module_function|private_class_method|public_class_method"
                  r"|private_constant|public_constant)(?![\w?!])[ \t]*(?P<rest>[^\n;]*)")
_ATTR = re.compile(r"attr_(?P<kind>reader|writer|accessor)(?![\w?!])[ \t(]*(?P<rest>[^\n;]*)")
_ALIAS = re.compile(r"(?:alias_method[ \t(]+:?(?P<a>[\w?!=]+)[ \t]*,[ \t]*:?(?P<b>[\w?!=]+)"
                    r"|alias[ \t]+:?(?P<c>[\w?!=]+)[ \t]+:?(?P<d>[\w?!=]+))")
_CONST = re.compile(r"(?P<name>[A-Z]\w*)[ \t]*=(?![=~>])")
_SYMS = re.compile(r":(?P<n>[A-Za-z_]\w*[?!=]?)|[\"'](?P<s>[A-Za-z_]\w*[?!=]?)[\"']")
_MAGIC = re.compile(r"#\s*(?:frozen_string_literal|encoding|coding|warn_indent|shareable_constant_value|typed)\s*:"
                    r"|#.*-\*-.*coding|#\s*rubocop:")


@dataclass
class _Body:
    """What one class or module body declares, in source order."""

    kids: list[Node] = field(default_factory=list)
    hidden: set[str] = field(default_factory=set)  # names a `private :x` or `private_constant` hides


def ruby_scan(text: str) -> Scan:
    """The engine scan, minus magic comments (frozen_string_literal and the like): never a doc."""
    s = scan(text, "ruby")
    keep = tuple(c for c in s.comments if not _MAGIC.match(text, c[0]))
    return s if keep == s.comments else Scan(s.text, s.nc, s.code, keep, s.depth)


def _line_end(code: str, i: int) -> int:
    j = code.find("\n", i)
    return len(code) if j < 0 else j


def _def_sig(s: Scan, at: int, end: int) -> str:
    """The parameters after `def name`: (a, b = 1), with or without parentheses in the source."""
    j = at
    while j < end and s.code[j] in " \t":
        j += 1
    if j < end and s.code[j] == "(":
        return norm(s.nc[j:match_paren(s.code, j) + 1])
    le = min(_line_end(s.code, j), end)
    rest = s.nc[j:le].split(";", 1)[0].strip()
    if not rest or rest.startswith("="):
        return ""
    return norm(f"({rest})")


def _sym_names(rest: str) -> list[str]:
    return [m.group("n") or m.group("s") for m in _SYMS.finditer(rest)]


def _def_node(s: Scan, k: int, m: re.Match, body_end: int, singleton: bool, kind: Kind,
              vis: str = "public") -> Node:
    name = m.group("name")
    if m.group("self") or singleton:
        name = "self." + name
    attrs = (("vis", "protected"),) if vis == "protected" else ()
    return Node(kind, name, sig=_def_sig(s, m.end(), body_end), doc=doc_before(s, k), attrs=attrs)


def _blocks_in(blocks, lo: int, hi: int):
    """The keyword blocks that start in [lo, hi), outermost first."""
    return [b for b in blocks if lo <= b[1] < hi]


def _body(s: Scan, blocks, lo: int, hi: int, depth: int, singleton: bool, out: _Body,
          nested: list[tuple[int, int, int]]) -> None:
    """Read one class/module body [lo, hi) at keyword depth `depth`; nested class/module blocks go to nested."""
    code = s.code
    starts = {b[1]: b for b in _blocks_in(blocks, lo, hi)}
    vis = "public"
    for k in line_starts(s, lo, hi, depth):
        le = min(_line_end(code, k), hi)
        line_vis = vis
        p = k
        vm = _VIS.match(code, k, le)
        if vm:
            word, rest = vm.group("vis"), vm.group("rest").strip()
            if not rest or rest.startswith("#"):
                if word in ("private", "protected", "public", "module_function"):
                    vis = "private" if word == "private" else ("protected" if word == "protected" else "public")
                continue
            if word in ("private_constant", "private_class_method", "private") and not rest.startswith("def"):
                for nm in _sym_names(rest):
                    out.hidden.add(("self." + nm) if word == "private_class_method" else nm)
                if not re.match(r"def\b", rest):
                    continue
            p = vm.start("rest")
            line_vis = "private" if word in ("private", "private_class_method") else "public"
        b = starts.get(p)
        if b is not None and b[0] == "def":
            m = _DEF.match(code, p)
            if m and m.group("self") and line_vis == "private" and p == k:
                line_vis = "public"  # a bare `private` does not reach `def self.x`
            if m and line_vis != "private":
                out.kids.append(_def_node(s, k, m, b[3], singleton, Kind.METHOD, line_vis))
            continue
        if b is not None and b[0] in ("class", "module"):
            if _SINGLETON.match(code, p):
                _body(s, blocks, b[2], b[3], depth + 1, True, out, nested)
            else:
                nested.append((p, b[2], b[3]))
            continue
        if p != k:  # private attr_reader / private alias: hidden
            continue
        m = _DEF.match(code, k)
        if m and (line_vis != "private" or m.group("self")):  # an endless def: no block
            out.kids.append(_def_node(s, k, m, le, singleton, Kind.METHOD, line_vis))
            continue
        if vis == "private":
            continue
        am = _ATTR.match(code, k, le)
        if am:
            extra = (("vis", "protected"),) if vis == "protected" else ()
            for nm in _sym_names(s.nc[am.start("rest"):le]):
                out.kids.append(Node(Kind.FIELD, nm, sig=f"attr_{am.group('kind')}", doc=doc_before(s, k),
                                     attrs=(("access", am.group("kind")),) + extra))
            continue
        al = _ALIAS.match(s.nc, k, le)
        if al:
            new, old = (al.group("a"), al.group("b")) if al.group("a") else (al.group("c"), al.group("d"))
            out.kids.append(Node(Kind.METHOD, ("self." if singleton else "") + new, doc=doc_before(s, k),
                                 attrs=(("alias", old),)))
            continue
        cm = _CONST.match(code, k, le)
        if cm and not singleton:
            if not _as_struct(s, blocks, k, cm, le, depth, out):
                out.kids.append(Node(Kind.CONSTANT, cm.group("name"), doc=doc_before(s, k),
                                     attrs=(("value", _value(s, cm.end(), le)),)))



_STRUCT_NEW = re.compile(r"(?:::+)?Struct\.new\s*\(")


def _struct_fields(args: str) -> list[str]:
    """Member names of a Struct.new call: symbols, plus non-leading string names."""
    out, first = [], True
    for m in _SYMS.finditer(args):
        if m.group("n"):
            out.append(m.group("n"))
        elif first and m.group("s") and m.group("s")[:1].isupper():
            pass  # Struct.new("Point", :x): the string is the class name, not a field
        elif m.group("s"):
            out.append(m.group("s"))
        first = False
    return out


def _as_struct(s: Scan, blocks, k: int, cm: re.Match, le: int, depth: int, out: "_Body") -> bool:
    """If this assignment is `Name = Struct.new(...)`, emit a class node with kind struct; True when so."""
    j = cm.end()
    while j < le and s.code[j] in " \t":
        j += 1
    m = _STRUCT_NEW.match(s.code, j)
    if not m:
        return False
    o = j + m.end() - m.start() - 1
    # m.end() is after '(', so the '(' is at m.end()-1
    o = m.end() - 1
    close = match_paren(s.code, o)
    fields = _struct_fields(s.nc[o + 1:close])
    kids = [Node(Kind.FIELD, f) for f in fields]
    # an optional do...end or { } block may add methods
    p = close + 1
    while p < len(s.code) and s.code[p] in " \t":
        p += 1
    if p < len(s.code) and (s.code[p] == "{" or s.code.startswith("do", p)):
        for b in blocks:
            if b[1] == p or (b[0] in ("do", "{") and b[1] >= p and b[1] <= p + 3):
                body = _Body()
                _body(s, blocks, b[2] if len(b) > 2 else p, b[3], depth + 1, False, body, [])
                kids.extend(body.kids)
                break
    out.kids.append(Node(Kind.CLASS, cm.group("name"), doc=doc_before(s, k),
                         attrs=(("kind", "struct"),), children=tuple(kids)))
    return True


def _uniq(kids: list[Node], hidden: set[str]) -> list[Node]:
    seen: set[tuple[Kind, str]] = set()
    out = []
    for n in kids:
        key = (n.kind, n.name)
        if key in seen or n.name in hidden:
            continue
        seen.add(key)
        out.append(n)
    return out


def _qualify(outer: str, name: str) -> str:
    if name.startswith("::"):
        return name[2:]
    return f"{outer}::{name}" if outer else name


def _type(s: Scan, blocks, at: int, open_end: int, close: int, outer: str, depth: int,
          out: list[Node]) -> None:
    """A class or module block at `at`: its node (unless a bare namespace), then its nested types."""
    code = s.code
    cm = _CLASS.match(code, at)
    mm = None if cm else _MODULE.match(code, at)
    m = cm or mm
    if m is None:
        return
    name = _qualify(outer, m.group("name"))
    head_end = m.end("name")
    sig = ""
    if cm and cm.group("sup"):
        sup = s.nc[cm.start("sup"):_line_end(code, cm.start("sup"))].split(";", 1)[0].strip()
        sig = "< " + norm(sup)
    body = _Body()
    nested: list[tuple[int, int, int]] = []
    _body(s, blocks, head_end, close, depth + 1, False, body, nested)
    kids = _uniq(body.kids, body.hidden)
    if cm or kids or not nested:
        ls = code.rfind("\n", 0, at) + 1
        out.append(Node(Kind.CLASS, name, sig=sig, doc=doc_before(s, ls if not code[ls:at].strip() else at),
                        attrs=(("kind", "class" if cm else "module"),), children=tuple(kids)))
    for p, oe, cl in nested:
        _type(s, blocks, p, oe, cl, name, depth + 1, out)


class RubyExtractor:
    name: ClassVar[str] = "ruby"
    version: ClassVar[str] = "5"

    def claims(self, path: str) -> bool:
        return path.endswith(RUBY_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        s = ruby_scan(_text(src))
        blocks = ruby_blocks(s.code)
        top = _Body()
        nested: list[tuple[int, int, int]] = []
        _body(s, blocks, 0, len(s.code), 0, False, top, nested)
        nodes = [Node(Kind.FUNCTION, n.name, sig=n.sig, doc=n.doc, attrs=n.attrs)
                 if n.kind is Kind.METHOD else n for n in _uniq(top.kids, top.hidden)]
        types: list[Node] = []
        for p, oe, cl in nested:
            _type(s, blocks, p, oe, cl, "", 0, types)
        return _container(src, "ruby", s, nodes + _merge_types(types))


def _merge_types(types: list[Node]) -> list[Node]:
    """One node per constant path: a class or module reopened in the same file keeps its first place."""
    out: list[Node] = []
    idx: dict[str, int] = {}
    for n in types:
        if n.name in idx:
            old = out[idx[n.name]]
            names = {(c.kind, c.name) for c in old.children}
            extra = tuple(c for c in n.children if (c.kind, c.name) not in names)
            out[idx[n.name]] = Node(Kind.CLASS, old.name, sig=old.sig or n.sig, doc=old.doc or n.doc,
                                    attrs=old.attrs, children=old.children + extra)
        else:
            idx[n.name] = len(out)
            out.append(n)
    return out
