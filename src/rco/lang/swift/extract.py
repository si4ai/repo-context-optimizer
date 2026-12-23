"""Code contracts for Swift (card 1367; no LLM, no deps).

A deterministic scanner (rco.lang.engine, lang "swift": nested block
comments, "..." and multi-line strings with `\\(...)` interpolation, raw
`#"..."#` strings, backtick names) masks comments and strings; declarations
are read in order, so attributes, modifiers, `#if` blocks and multi-line
signatures all work. Bodies are dropped. Each file is one SRCMODULE node
(lang swift). Its children: CLASS (kind: class, struct, enum, protocol,
actor, extension, typealias, associatedtype), FUNCTION (top-level `func`
and `macro`), METHOD (`func`, `init`, `subscript`), FIELD (`var`, `let`
and enum cases) and CONSTANT (a top-level or `static` `let`). An
`extension X` is a CLASS named X of kind extension; extensions with the
same header in one file merge.

Public means `open`, `public` or `package` (Swift's default is internal).
A member of a protocol, a case of an enum and a member of a `public
extension` with no access word of its own take the container's access. An
extension is shown when it is public, has a public member, or adds a
conformance and is not `private` or `fileprivate`.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.lang.brace import decorators_attr, skip_ws, split_top, with_decorators
from rco.lang.common import _container, _text, _value
from rco.lang.engine import Scan, doc_before, match_brace, match_paren, norm, scan
from rco.core.model import Kind, Node, SourceFile

SWIFT_EXT = (".swift",)
ACCESS = ("open", "public", "package", "internal", "fileprivate", "private")
PUBLIC = ("open", "public", "package")
MODS = ACCESS + ("final", "static", "override", "mutating", "nonmutating", "convenience",
                 "required", "dynamic", "lazy", "weak", "unowned", "optional", "indirect",
                 "nonisolated", "isolated", "distributed", "prefix", "postfix", "infix",
                 "consuming", "borrowing", "__consuming")
_KEEP = ("static", "class", "final", "override", "mutating", "convenience", "required",
         "nonisolated", "lazy", "weak", "optional", "indirect")
TYPES = ("class", "struct", "enum", "protocol", "actor", "extension")
KEYWORDS = TYPES + ("typealias", "associatedtype", "func", "init", "deinit", "subscript", "var",
                    "let", "case", "operator", "precedencegroup", "macro", "import")
_ID = r"(?:[A-Za-z_][\w]*|`[^`\n]+`)"
_WORD = re.compile(r"[A-Za-z_]\w*")
_OPNAME = re.compile(r"[/=\-+!*%<>&|^~?.]+")
_NOISE = frozenset({"available", "discardableResult", "inlinable", "usableFromInline", "frozen"})  # compiler hints
_ATTR = re.compile(r"@[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
_DECL_START = re.compile(
    r"(?:@[A-Za-z_]|#(?:if|elseif|else|endif|warning|error|sourceLocation)\b|(?:"
    + "|".join(sorted(MODS + KEYWORDS, key=len, reverse=True))
    + r")(?![\w$])(?!\s*[.:=,)\]]))")
_SET_SUFFIX = re.compile(r"\(\s*(?:set|safe|unsafe)\s*\)")


def _skip_attrs(code: str, i: int, hi: int) -> int:
    """Index after attributes at i: @Name, @Name(args), @a.b."""
    while True:
        i = skip_ws(code, i, hi)
        m = _ATTR.match(code, i, hi)
        if not m:
            return i
        i = m.end()
        if i < hi and code[i] == "(":
            i = min(match_paren(code, i) + 1, hi)


def _mods(code: str, i: int, hi: int) -> tuple[list[str], int]:
    """Modifiers at i (attributes between them skipped); `private(set)` counts as `private(set)`."""
    out: list[str] = []
    while True:
        i = _skip_attrs(code, i, hi)
        m = _WORD.match(code, i, hi)
        if not m:
            return out, i
        w = m.group(0)
        e = m.end()
        if w == "class":  # `class func`: a modifier; `class Name`: a declaration
            k = skip_ws(code, e, hi)
            n = _WORD.match(code, k, hi)
            if not n or n.group(0) not in MODS + ("func", "var", "let", "subscript", "class"):
                return out, i
        elif w not in MODS:
            return out, i
        sm = _SET_SUFFIX.match(code, e, hi)
        if sm:
            w += "(set)" if "set" in sm.group(0) else ""
            e = sm.end()
        if e < hi and (code[e].isalnum() or code[e] in "_.:(=,"):
            return out, i  # `optional.map`, `lazy:`: a use, not a modifier
        out.append(w)
        i = skip_ws(code, e, hi)


def _access(mods: list[str]) -> str:
    return next((m for m in mods if m in ACCESS), "")


def _next_tok(code: str, i: int, hi: int) -> int:
    while i < hi and code[i] in " \t\r\n":
        i += 1
    return i


def _starts_decl(code: str, k: int, hi: int) -> bool:
    return k >= hi or code[k] == "}" or bool(_DECL_START.match(code, k, hi))


def _expr_end(code: str, i: int, hi: int) -> int:
    """Index after the statement or value that starts at i: a `;` or a newline outside
    brackets after which a declaration starts (or the scope ends)."""
    d = 0
    j = i
    while j < hi:
        ch = code[j]
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d = max(0, d - 1)
        elif d == 0 and ch == ";":
            return j + 1
        elif d == 0 and ch == "\n" and _starts_decl(code, _next_tok(code, j, hi), hi):
            return j
        j += 1
    return hi


def _header_end(code: str, i: int, hi: int, eq: bool) -> int:
    """Index of the `{` (or, with eq, the `=`) that ends a declaration header from i, or of
    the newline after which the next declaration starts."""
    d = a = 0
    j = i
    while j < hi:
        ch = code[j]
        if ch in "([":
            d += 1
        elif ch in ")]":
            d = max(0, d - 1)
        elif ch == "<" and j > i and (code[j - 1].isalnum() or code[j - 1] in "_>?])"):
            a += 1
        elif ch == ">" and a and code[j - 1] != "-":
            a -= 1
        elif d == 0 and ch == "{":
            return j
        elif d == 0 and ch == "=" and eq and a == 0:
            if code[j + 1:j + 2] == "=" or code[j - 1:j] in "!<>=":
                j += 2
                continue
            return j
        elif d == 0 and ch == "\n" and _starts_decl(code, _next_tok(code, j, hi), hi):
            return j
        elif d == 0 and ch == ";":
            return j
        j += 1
    return hi


def _name(s: Scan, m: re.Match) -> str:
    """The declared name as written (a backtick name is masked in code, kept in nc)."""
    return re.sub(r"\s+", "", s.nc[m.start():m.end()]).replace("`", "")


def _clean(s: Scan, a: int, b: int) -> str:
    return re.sub(r",\s*\)", ")", norm(s.nc[a:b]))


def _accessors(s: Scan, o: int, close: int) -> str:
    """` { get set }` when the block at o holds only accessor words (a protocol requirement)."""
    inner = s.code[o + 1:close]
    words = _WORD.findall(inner)
    if words and set(words) <= {"get", "set", "async", "throws", "mutating", "nonmutating"} \
            and not re.search(r"[^\w\s]", inner):
        return " { " + " ".join(words) + " }"
    return ""


def _attrs(kind: str | None, mods: list[str]) -> tuple[tuple[str, str], ...]:
    a = [("kind", kind)] if kind else []
    a += [(m, "1") for m in _KEEP if m in mods]
    acc = _access(mods)
    if acc in ("open", "package"):
        a.append(("vis", acc))
    return tuple(sorted(a))


class _Ctx:
    """Where members sit: their default access, and whether every member is shown."""

    __slots__ = ("inherit", "top", "kind")

    def __init__(self, kind: str, inherit: bool, top: bool = False) -> None:
        self.kind, self.inherit, self.top = kind, inherit, top


def _visible(mods: list[str], ctx: _Ctx) -> bool:
    acc = _access(mods)
    if acc in PUBLIC:
        return True
    if acc:
        return False
    return ctx.inherit


def _walk(s: Scan, lo: int, hi: int, ctx: _Ctx) -> list[Node]:
    code = s.code
    nodes: list[Node] = []
    i = lo
    while True:
        i = skip_ws(code, i, hi)
        if i >= hi:
            break
        if code[i] == ";":
            i += 1
            continue
        if code[i] == "#" and re.match(r"#(?:if|elseif|else|endif|warning|error|sourceLocation)\b",
                                       code[i:i + 16]):
            le = code.find("\n", i, hi)
            le = hi if le < 0 else le
            if code.startswith(("#warning", "#error", "#sourceLocation"), i):
                le = max(le, min(match_paren(code, code.find("(", i, hi)) + 1, hi)
                         if code.find("(", i, hi) >= 0 else le)
            i = le
            continue
        start = i
        deco = decorators_attr(s, i, _skip_attrs(code, i, hi), "at", _NOISE)
        mods, j = _mods(code, i, hi)
        m = _WORD.match(code, j, hi)
        kw = m.group(0) if m else ""
        if kw not in KEYWORDS or (m and m.end() < hi and (code[m.end()].isalnum() or code[m.end()] in ".:")):
            e = _expr_end(code, i, hi)
            i = e if e > i else i + 1
            continue
        before = len(nodes)
        i = _decl(s, start, kw, m.end(), mods, hi, ctx, nodes)
        with_decorators(nodes, before, deco)
    return nodes


def _decl(s: Scan, start: int, kw: str, at: int, mods: list[str], hi: int, ctx: _Ctx,
          nodes: list[Node]) -> int:
    """Read one declaration (keyword kw ends at `at`); append its node; return where it ends."""
    code = s.code
    doc = doc_before(s, start)
    if kw in TYPES:
        k = skip_ws(code, at, hi)
        nm = re.compile(rf"{_ID}(?:\s*\.\s*{_ID})*").match(code, k, hi)
        if not nm:
            return max(at, _expr_end(code, at, hi))
        name = _name(s, nm)
        o = _header_end(code, nm.end(), hi, eq=False)
        sig = _clean(s, nm.end(), o)
        if o >= hi or code[o] != "{":
            return max(o, at)
        close = min(match_brace(code, o), hi)
        acc = _access(mods)
        if kw == "extension":
            inherit = acc in PUBLIC
            kids = _walk(s, o + 1, close, _Ctx(kw, inherit))
            show = inherit or bool(kids) or (bool(sig) and acc not in ("private", "fileprivate"))
        else:
            show = _visible(mods, ctx)
            kids = _walk(s, o + 1, close, _Ctx(kw, kw == "protocol")) if show else []
        if show:
            nodes.append(Node(Kind.CLASS, name, sig=sig, doc=doc, attrs=_attrs(kw, mods),
                              children=tuple(kids)))
        return close + 1
    if kw in ("typealias", "associatedtype"):
        k = skip_ws(code, at, hi)
        nm = re.compile(_ID).match(code, k, hi)
        e = _expr_end(code, at, hi)
        if nm and _visible(mods, ctx):
            nodes.append(Node(Kind.CLASS, _name(s, nm), sig=_clean(s, nm.end(), e),
                              doc=doc, attrs=_attrs(kw, mods)))
        return max(e, at)
    if kw in ("func", "macro", "init", "subscript"):
        k = skip_ws(code, at, hi)
        if kw in ("func", "macro"):
            nm = re.compile(_ID).match(code, k, hi) or _OPNAME.match(code, k, hi)
            if not nm:
                return max(at, _expr_end(code, at, hi))
            name, k = _name(s, nm), nm.end()
        else:
            name = kw
            if k < hi and code[k] in "?!":
                name += code[k]
                k += 1
        o = _header_end(code, k, hi, eq=kw == "macro")
        sig = _clean(s, k, o)
        end = o
        if o < hi and code[o] == "{":
            close = min(match_brace(code, o), hi)
            if kw == "subscript":
                sig += _accessors(s, o, close)
            end = close + 1
        elif o < hi and code[o] == "=":
            end = _expr_end(code, o + 1, hi)
        if _visible(mods, ctx):
            kind = Kind.FUNCTION if ctx.top else Kind.METHOD
            nodes.append(Node(kind, name, sig=sig, doc=doc, attrs=_attrs(None, mods)))
        return max(end, at)
    if kw in ("var", "let"):
        k = skip_ws(code, at, hi)
        nm = re.compile(_ID).match(code, k, hi)
        o = _header_end(code, k, hi, eq=True)
        end = o
        val = ""
        extra = ""
        if o < hi and code[o] == "=":
            end = _expr_end(code, o + 1, hi)
            vend = end
            br = _header_end(code, o + 1, end, eq=False)  # `= 0 { didSet {...} }`
            if br < end and code[br] == "{":
                vend = br
            val = _value(s, o + 1, vend)
        elif o < hi and code[o] == "{":
            close = min(match_brace(code, o), hi)
            extra = _accessors(s, o, close)
            end = close + 1
        if nm and _visible(mods, ctx):
            name = _name(s, nm)
            typ = s.nc[nm.end():o].strip()
            typ = norm(typ[1:]) if typ.startswith(":") else ""
            const = kw == "let" and (ctx.top or "static" in mods or "class" in mods)
            attrs = list(_attrs(None, mods))
            if kw == "let":
                attrs.append(("let", "1"))
            if val and val != "...":
                attrs.append(("value", val))
            nodes.append(Node(Kind.CONSTANT if const else Kind.FIELD, name, sig=typ + extra, doc=doc,
                              attrs=tuple(sorted(attrs))))
        return max(end, at)
    if kw == "case":
        e = _expr_end(code, at, hi)
        if ctx.kind == "enum":  # a case has its enum's access
            for part in split_top(s.nc[at:e]):
                pm = re.match(rf"\s*({_ID})\s*(\(.*\))?\s*(?:=\s*(.+))?$", part, re.S)
                if pm:
                    attrs = (("value", norm(pm.group(3))),) if pm.group(3) else ()
                    nodes.append(Node(Kind.FIELD, pm.group(1).replace("`", ""),
                                      sig=norm(pm.group(2) or ""), doc=doc, attrs=attrs))
        return max(e, at)
    if kw in ("deinit", "precedencegroup"):
        o = _header_end(code, at, hi, eq=False)
        return (min(match_brace(code, o), hi) + 1) if o < hi and code[o] == "{" else max(o, at)
    # import, operator: one line
    return max(_expr_end(code, at, hi), at)


def _merge(nodes: list[Node]) -> list[Node]:
    """Extensions of one type with the same header (`extension Session {` twice) merge."""
    out: list[Node] = []
    idx: dict[tuple[str, str], int] = {}
    for n in nodes:
        if n.kind is Kind.CLASS and dict(n.attrs).get("kind") == "extension":
            key = (n.name, n.sig)
            if key in idx:
                old = out[idx[key]]
                out[idx[key]] = Node(Kind.CLASS, old.name, sig=old.sig, doc=old.doc or n.doc,
                                     attrs=old.attrs, children=old.children + n.children)
                continue
            idx[key] = len(out)
        out.append(n)
    return out


class SwiftExtractor:
    name: ClassVar[str] = "swift"
    version: ClassVar[str] = "5"

    def claims(self, path: str) -> bool:
        return path.endswith(SWIFT_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        s = scan(_text(src), "swift")
        return _container(src, "swift", s, _merge(_walk(s, 0, len(s.code), _Ctx("file", False, True))))
