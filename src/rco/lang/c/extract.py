"""Code contract for C and C++ (rco.lang.common has the shape), card 1368.

Signatures come from headers (C_HEADER_EXT): functions, structs,
classes, unions, enums, typedefs and `using` aliases, extern and constant
variables, and `#define` macros with a body that are not include guards.
A source file (C_SOURCE_EXT) shows the same kinds of node for what it
defines, minus what stays inside the file: `static` functions and
variables, and macros. A member defined outside its class (`T Class::name(...)`)
is a method node whose sig holds the qualified name.

Best effort, by a scanner, not a compiler: no macro is expanded and no
template instantiated. Preprocessor lines are read for macros and then
blanked, so `#if` branches are both read (a name declared in two branches
shows once). Namespaces and `extern "C"` blocks are transparent; the names
in an anonymous namespace or one named detail, details, internal, impl or
priv are left out, as are names that start with `_`. In a class only the
public members show (a struct's members are public until a label says
otherwise). A statement the scanner cannot read is skipped.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.lang.common import _container, _text, _value
from rco.lang.engine import Scan, doc_before, match_brace, match_paren, norm, scan
from rco.core.model import Kind, Node, SourceFile

C_HEADER_EXT = (".h", ".hh", ".hpp", ".hxx", ".h++", ".inl", ".ipp")
C_SOURCE_EXT = (".c", ".cc", ".cpp", ".cxx", ".c++")
C_EXT = C_SOURCE_EXT + C_HEADER_EXT

_PRIVATE_NS = frozenset({"detail", "details", "internal", "impl", "priv"})
_GUARD = re.compile(r"\w*_(?:H|HH|HPP|HXX|INCLUDED|H_INCLUDED)_*$|_+\w*_H_*$")
_DEFINE = re.compile(r"#\s*define\s+(?P<name>[A-Za-z_]\w*)(?P<args>\([^)]*\))?(?P<body>.*)", re.S)
_ID = re.compile(r"[A-Za-z_~]\w*")
_MACRO_LINE = re.compile(r"[A-Z][A-Z0-9_]{2,}[ \t]*(?:\([^()\n]*\))?[ \t]*\n")
_ACCESS = re.compile(r"(public|private|protected)\s*:(?!:)")
_CLASS = re.compile(r"(?:typedef\s+)?(?P<kw>enum\s+class|enum\s+struct|class|struct|union|enum)\b")
_NOT_NAMES = frozenset({
    "if", "for", "while", "switch", "return", "sizeof", "alignof", "alignas", "decltype", "noexcept",
    "static_assert", "__attribute__", "__declspec", "throw", "typeid", "requires", "template",
    "operator", "new", "delete", "explicit", "_Pragma", "__pragma"})
_SKIP_FIRST = frozenset({"static_assert", "friend", "using", "typedef", "template", "return",
                         "goto", "case", "default", "namespace", "if", "for", "while", "do", "switch"})


def _lang_attr(path: str) -> str:
    return "c" if path.endswith((".c", ".h")) else "cpp"


def _public(name: str) -> bool:
    return bool(name) and not name.startswith("_")


def _directives(text: str, s: Scan) -> tuple[Scan, list[tuple[int, str]]]:
    """The scan with preprocessor lines blanked in code and nc, and each directive (offset, text)."""
    code, nc = list(s.code), list(s.nc)
    out: list[tuple[int, str]] = []
    i, n = 0, len(text)
    while i < n:
        j = text.find("\n", i)
        j = n if j < 0 else j
        k = i
        while k < j and s.code[k] in " \t\r":
            k += 1
        if k < j and s.code[k] == "#":
            while j < n and text[i:j].rstrip("\r").endswith("\\"):
                nxt = text.find("\n", j + 1)
                j = n if nxt < 0 else nxt
            out.append((k, re.sub(r"\\\r?\n", " ", "".join(nc[k:j]))))
            for x in range(k, j):
                if code[x] != "\n":
                    code[x] = " "
                    nc[x] = " "
        i = j + 1
    return Scan(s.text, "".join(nc), "".join(code), s.comments, s.depth), out


def _macros(s: Scan, dirs: list[tuple[int, str]]) -> list[Node]:
    out: list[Node] = []
    guards = set()
    for _, d in dirs:
        m = re.match(r"#\s*ifndef\s+(\w+)", d)
        if m:
            guards.add(m.group(1))
    for at, d in dirs:
        m = _DEFINE.match(d)
        if not m:
            continue
        name, args, body = m.group("name"), m.group("args"), norm(m.group("body"))
        if not _public(name) or name in guards and not body or _GUARD.match(name) and not body:
            continue
        if not body and not args:
            continue  # a configuration flag, not API
        attrs = [("macro", "1")]
        if args is not None:
            out.append(Node(Kind.FUNCTION, name, sig=norm(args), doc=doc_before(s, at), attrs=tuple(attrs)))
        else:
            v = body if len(body) <= 80 else "..."
            out.append(Node(Kind.CONSTANT, name, doc=doc_before(s, at), attrs=tuple(sorted(attrs + [("value", v)]))))
    return out


def _skip_macro_lines(code: str, i: int, hi: int) -> int:
    """Past leading lines that are only an ALL_CAPS macro (FMT_BEGIN_NAMESPACE, Q_OBJECT)."""
    while i < hi:
        m = _MACRO_LINE.match(code, i)
        if not m or m.end() > hi:
            return i
        i = m.end()
        while i < hi and code[i] in " \t\r\n":
            i += 1
    return i


def _template_end(code: str, i: int, hi: int) -> int:
    """End of a `template <...>` prefix at i (after its >), or i when there is none."""
    m = re.compile(r"template\s*<").match(code, i)
    if not m:
        return i
    d, j = 0, m.end() - 1
    while j < hi:
        c = code[j]
        if c == "(":
            j = match_paren(code, j) + 1
            continue
        if c == "<":
            d += 1
        elif c == ">":
            d -= 1
            if d == 0:
                j += 1
                while j < hi and code[j] in " \t\r\n":
                    j += 1
                return _template_end(code, j, hi)  # template <..> template <..>
        j += 1
    return hi


def _stmt_end(code: str, i: int, hi: int) -> int:
    """The first ; { or } at paren and bracket depth 0 from i, or hi."""
    d = 0
    j = i
    while j < hi:
        c = code[j]
        if c in "([":
            d += 1
        elif c in ")]":
            d -= 1
        elif d <= 0 and c in ";{}":
            return j
        j += 1
    return hi


_INIT_LIST = re.compile(r"\)[\s\w&]*?(?<!:):(?!:)")


def _body_open(code: str, t: int, j: int, hi: int) -> int:
    """The { that opens a function body, past braces of a constructor's init list (`: a_{1}, b_{2} {`)."""
    while j < hi and code[j] == "{":
        k = j - 1
        while k > 0 and code[k] in " \t\r\n":
            k -= 1
        if not (code[k].isalnum() or code[k] in "_>"):
            return j
        if not _INIT_LIST.search(code, t, j):
            return j
        e = match_brace(code, j)
        n = e + 1
        while n < hi and code[n] in " \t\r\n":
            n += 1
        if n < hi and code[n] == ",":
            j = _stmt_end(code, n + 1, hi)
            continue
        if n < hi and code[n] == "{":
            return n
        return j
    return j


def _fn_name(head: str) -> tuple[str, int] | None:
    """(name, offset of its open paren) of the function a statement declares, or None.

    The name is the identifier before the first ( at paren depth 0 that is not
    an attribute (decltype, alignas, __attribute__, an ALL_CAPS macro with a
    later paren); `operator...` names are read whole.
    """
    m = re.search(r"\boperator\s*(?:\(\s*\)|\[\s*\]|new\s*\[\s*\]|delete\s*\[\s*\]|\"\"\s*\w+|[^\s\w(]+|"
                  r"\s+[\w:<>,*&\s]+?)\s*\(", head)
    if m:
        op = head[m.start() + 8:m.end() - 1].strip()
        return norm("operator" + (" " if op[:1].isalpha() or op[:1] == "_" else "") + op), m.end() - 1
    j = 0
    while j < len(head):
        if head[j] != "(":
            j += 1
            continue
        k = j
        while k > 0 and head[k - 1] in " \t\r\n":
            k -= 1
        e = k
        while k > 0 and (head[k - 1].isalnum() or head[k - 1] in "_~:"):
            k -= 1
        name = head[k:e].split("::")[-1]
        close = match_paren(head, j)
        later = "(" in head[close + 1:]
        if name in _NOT_NAMES or (re.fullmatch(r"[A-Z][A-Z0-9_]*", name or "-") and later):
            j = close + 1
            continue
        if not name or name[0].isdigit():
            return None
        return name, j
    return None


def _fnptr(head: str) -> str:
    m = re.search(r"\(\s*\*\s*(?:const\s+)?(\w+)\s*\)\s*\(", head)
    return m.group(1) if m else ""


def _last_name(head: str) -> str:
    """The declared name: the identifier before `=`, `[` or `:` (a bit field), or the last one."""
    h = re.split(r"=|\[|(?<!:):(?!:)|\{", head, maxsplit=1)[0]
    ids = _ID.findall(h)
    return ids[-1] if ids else ""


class CExtractor:
    name: ClassVar[str] = "c"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(C_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        s0 = scan(text, "c")
        lang = _lang_attr(src.path)
        source = not src.path.endswith(C_HEADER_EXT)
        s, dirs = _directives(text, s0)
        nodes: list[Node] = []
        self._walk(s, 0, len(s.code), nodes, None, source=source)
        if not source:
            nodes += _macros(s, dirs)
        seen: set[tuple[str, str, str]] = set()
        out: list[Node] = []
        for n in nodes:
            key = (n.kind.value, n.name, n.sig)
            if key not in seen:
                seen.add(key)
                out.append(n)
        return _container(src, lang, s, out)

    def _walk(self, s: Scan, lo: int, hi: int, out: list[Node], cls: str | None,
              public: bool = True, source: bool = False) -> None:
        """Declarations in code[lo:hi]: the top level (cls None) or a class body (cls its name).

        source: a .c or .cpp file, whose `static` top-level functions and variables are not shown."""
        code = s.code
        i = lo
        while i < hi:
            while i < hi and code[i] in " \t\r\n;":
                i += 1
            if i >= hi:
                return
            if code[i] == "}":
                i += 1
                continue
            i = _skip_macro_lines(code, i, hi)
            if i >= hi:
                return
            if cls is not None:
                a = _ACCESS.match(code, i)
                if a:
                    public = a.group(1) == "public"
                    i = a.end()
                    continue
            start = i
            t = _template_end(code, i, hi)
            j = _stmt_end(code, t, hi)
            if j >= hi:
                return
            if code[j] == "}":
                i = j + 1
                continue
            head = code[t:j]
            if code[j] == ";":
                if public:
                    self._decl(s, start, t, j, out, cls, source)
                i = j + 1
                continue
            # a block: namespace, extern "C", a class, a function body or an initializer
            ns = re.match(r"(?:inline\s+)?namespace\b\s*([\w:]*)", head)
            if ns and cls is None:
                close = match_brace(code, j)
                nm = ns.group(1).split("::")[-1]
                if nm and nm not in _PRIVATE_NS and _public(nm):
                    self._walk(s, j + 1, close, out, None, source=source)
                i = close + 1
                continue
            if cls is None and re.match(r'extern\s*"C(?:\+\+)?"\s*$', s.nc[t:j].strip()):
                close = match_brace(code, j)
                self._walk(s, j + 1, close, out, None, source=source)
                i = close + 1
                continue
            cm = _CLASS.match(head)
            if cm and "(" not in re.sub(r"\[\[.*?\]\]|alignas\s*\([^)]*\)|__attribute__\s*\(\(.*?\)\)|"
                                        r"__declspec\s*\([^)]*\)|<[^<>]*>", "", head):
                close = match_brace(code, j)
                e = _stmt_end(code, close + 1, hi)
                tail = code[close + 1:e] if e < hi and code[e] == ";" else ""
                if public:
                    n = self._class(s, start, t, j, close, tail, cm.group("kw"))
                    if n is not None:
                        out.append(n)
                i = (e + 1) if tail or (e < hi and code[e] == ";" and not code[close + 1:e].strip()) else close + 1
                continue
            if "(" in head and not re.search(r"=\s*$|=\s*[^=(]*$", head.split("(", 1)[0]):
                b = _body_open(code, t, j, hi)
                close = match_brace(code, b)
                if public:
                    self._func(s, start, t, b, out, cls, body=True, source=source)
                i = close + 1
                continue
            # an initializer: `int xs[] = {1, 2};`
            close = match_brace(code, j)
            e = _stmt_end(code, close + 1, hi)
            if public:
                self._decl(s, start, t, j, out, cls, source)
            i = (e + 1) if e < hi and code[e] == ";" else close + 1

    def _class(self, s: Scan, start: int, t: int, o: int, close: int, tail: str, kw: str) -> Node | None:
        code = s.code
        head = code[t:o]
        tmpl = norm(s.nc[start:t])
        kw = re.sub(r"\s+", " ", kw)
        after = head[_CLASS.match(head).end():]
        after = re.sub(r"\[\[.*?\]\]|alignas\s*\([^)]*\)|__attribute__\s*\(\(.*?\)\)|__declspec\s*\([^)]*\)", " ", after)
        m = re.match(r"\s*(?:[A-Z][A-Z0-9_]*\s+)*(?P<name>[A-Za-z_]\w*(?:::\w+)*)?\s*(?P<rest>.*)", after, re.S)
        name = (m.group("name") or "") if m else ""
        rest = norm(m.group("rest")) if m else ""
        if head.lstrip().startswith("typedef") or not name:
            ids = _ID.findall(tail.split(",")[0])
            name = ids[-1] if ids else name
        name = name.split("::")[-1]
        if not _public(name) or name in ("final",):
            return None
        sig = norm(" ".join(x for x in (tmpl, rest) if x))
        kids: list[Node] = []
        if kw.startswith("enum"):
            body = code[o + 1:close]
            for part in _split_top(body):
                nm = _ID.match(part.strip())
                if nm and _public(nm.group(0)):
                    kids.append(Node(Kind.CONSTANT, nm.group(0)))
        else:
            self._walk(s, o + 1, close, kids, name, public=kw != "class")
        return Node(Kind.CLASS, name, sig=sig, doc=doc_before(s, start),
                    attrs=(("kind", kw.replace(" ", "_")),), children=tuple(kids))

    def _func(self, s: Scan, start: int, t: int, j: int, out: list[Node], cls: str | None,
              body: bool = False, source: bool = False) -> bool:
        head = s.code[t:j]
        got = _fn_name(head)
        if got is None:
            return False
        name, p = got
        lead = head[:p]
        lead = lead[:lead.rfind(name)] if name in lead else lead
        ctor = cls is not None and (name == cls or name == "~" + cls or name.startswith("~"))
        if not ctor and not re.search(r"[\w*&>\]]", re.sub(r"\b[A-Z][A-Z0-9_]+\b", "", lead)) \
                and not name.startswith("operator"):
            if cls is None or not re.search(r"\w", lead):
                if not (cls is not None and name.startswith("operator")):
                    return False  # FOO(x): a macro call
        if any(w in _SKIP_FIRST for w in _ID.findall(lead)[:1]) and not lead.lstrip().startswith("template"):
            return False
        if source and cls is None and re.search(r"\bstatic\b", lead):
            return False  # internal linkage: not seen outside this file
        if not _public(name.lstrip("~")):
            return False
        end = j
        if body:  # drop a constructor's init list: `T(int x) : x_(x) {`
            close = match_paren(s.code, t + p)
            m = re.compile(r"[^:{]*?(?<!:):(?!:)").match(s.code, close + 1, j)
            if m and "->" not in s.code[close + 1:m.end()]:
                end = m.end() - 1
        sig = norm(s.nc[start:end])
        member = cls is not None or bool(source and re.search(r"\w\s*::\s*~?\w+\s*$", lead + name))
        kind = Kind.METHOD if member else Kind.FUNCTION
        attrs = (("inline", "1"),) if body and not source else ()
        out.append(Node(kind, name, sig=sig, doc=doc_before(s, start), attrs=attrs))
        return True

    def _decl(self, s: Scan, start: int, t: int, j: int, out: list[Node], cls: str | None,
              source: bool = False) -> None:
        code = s.code
        head = code[t:j]
        h = head.strip()
        if not h:
            return
        if source and cls is None and re.search(r"\bstatic\b", re.split(r"=|\{|\(", h, maxsplit=1)[0]):
            return  # internal linkage: not seen outside this file
        first = _ID.match(h)
        w = first.group(0) if first else ""
        if w in ("friend", "static_assert", "namespace", "template") or h.startswith("using namespace"):
            return
        if w == "using":
            m = re.match(r"using\s+(\w+)\s*=", h)
            if m and _public(m.group(1)):
                out.append(Node(Kind.CLASS, m.group(1), sig=norm(s.nc[start:j]), doc=doc_before(s, start),
                                attrs=(("kind", "alias"),)))
            return
        if w == "typedef":
            name = _fnptr(h) or _last_name(h)
            if _public(name):
                out.append(Node(Kind.CLASS, name, sig=norm(s.nc[start:j]), doc=doc_before(s, start),
                                attrs=(("kind", "typedef"),)))
            return
        if re.fullmatch(r"(?:class|struct|union|enum(?:\s+class|\s+struct)?)\s+(?:[A-Z][A-Z0-9_]*\s+)*[\w:]+"
                        r"(?:\s*:\s*[\w:\s]+)?", h):
            return  # a forward declaration
        fp = _fnptr(h)
        if fp:
            if _public(fp):
                kind = Kind.FIELD if cls is not None else Kind.CONSTANT
                out.append(Node(kind, fp, sig=norm(s.nc[start:j]), doc=doc_before(s, start),
                                attrs=(("var", "1"),)))
            return
        pre = re.split(r"=|\{", h, maxsplit=1)[0]
        if "(" in pre or re.search(r"\boperator\b", h):
            self._func(s, start, t, j, out, cls, source=source)
            return
        name = _last_name(h)
        ids = _ID.findall(pre)
        if not _public(name) or len(ids) < 2 and cls is None:
            return  # a lone word: a macro call with no parens
        if cls is not None:
            typ = norm(pre[:pre.rfind(name)]) if name in pre else ""
            out.append(Node(Kind.FIELD, name, sig=typ, doc=doc_before(s, start)))
            return
        attrs = [("var", "1")]
        if "=" in h:
            eq = t + h.index("=") + (len(head) - len(head.lstrip())) + 1
            attrs.append(("value", _value(s, eq, j)))
        typ = norm(s.nc[start:t] + " " + pre[:pre.rfind(name)]) if name in pre else ""
        out.append(Node(Kind.CONSTANT, name, sig=typ, doc=doc_before(s, start), attrs=tuple(sorted(attrs))))


def _split_top(body: str) -> list[str]:
    """Split an enum body at commas outside brackets."""
    out, d, cur = [], 0, []
    for c in body:
        if c in "([{<":
            d += 1
        elif c in ")]}>":
            d -= 1
        if c == "," and d <= 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
    out.append("".join(cur))
    return out
