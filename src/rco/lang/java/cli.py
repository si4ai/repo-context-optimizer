"""CLI commands and flags for picocli @Command classes (tree-contract section 6).

Read from one Java or Kotlin file, nothing compiled or run. A `@Command`
class is a COMMAND named by `name = "..."` or the kebab-case class name.
`@Command` methods on that class, and other `@Command` classes listed in
`subcommands = {Serve.class}` (or `Serve::class`), are subcommands
(`shop serve`). `@Option(names = {"-p", "--port"})` and `@Parameters`
fields or method parameters are FLAG children. A file that never names
Command, Option or Parameters gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import doc_before, find_open, line_starts, match_brace, match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_STR = re.compile(r'"(?:\\.|[^"\\])*"')
_CLASS = re.compile(r"\bclass\s+(\w+)")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ANN = re.compile(r"@((?:[A-Za-z_][A-Za-z0-9_]*::)*[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)")
_METHOD = re.compile(
    r"(?:public|protected|private|internal|open|override|fun|void|int|boolean|long|String|File)\s+"
)
_FUN = re.compile(r"\bfun\s+(\w+)\s*\(")
_JMETHOD = re.compile(
    r"(?:public|protected|private|static|final|synchronized|native|abstract|\s)*"
    r"(?:[\w.<>,\[\]?]+\s+)+(\w+)\s*\("
)


def _kebab(name: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name).replace("_", "-").lower()


def _strings(text: str) -> list[str]:
    return [m.group(0)[1:-1] for m in _STR.finditer(text)]


def _lang_of(path: str) -> str:
    return "kotlin" if path.endswith(".kt") else "java"


def _doc_anchor(s, k: int) -> int:
    ls = s.text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = s.text.rfind("\n", 0, ls - 1) + 1
        strip = s.code[prev:ls].strip()
        if not (strip.startswith("@") or strip.startswith("/**") or strip.startswith("*")
                or strip.startswith("/*")):
            break
        ls = prev
    return ls


def _split_commas(text: str) -> list[str]:
    parts: list[str] = []
    d = 0
    last = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d = max(0, d - 1)
        elif ch == "," and d == 0:
            parts.append(text[last:i].strip())
            last = i + 1
    tail = text[last:].strip()
    if tail:
        parts.append(tail)
    return parts


def _ann_list(s, lo: int, hi: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i = lo
    while True:
        j = s.code.find("@", i, hi)
        if j < 0:
            break
        m = _ANN.match(s.code, j)
        if not m:
            i = j + 1
            continue
        name = m.group(1).split(".")[-1].split("::")[-1]
        p = m.end()
        while p < hi and s.code[p] in " \t":
            p += 1
        if p < hi and s.code[p] == "(":
            close = match_paren(s.code, p)
            inner = s.nc[p + 1:close] if close > p else ""
            out.append((name, inner))
            i = close + 1 if close >= p else p + 1
        else:
            out.append((name, ""))
            i = p
    return out


def _kw(inner: str) -> dict[str, str]:
    kv: dict[str, str] = {}
    for part in _split_commas(inner):
        if "=" not in part:
            continue
        k, _, v = part.partition("=")
        kv[k.strip()] = v.strip()
    return kv


def _name_of(inner: str, fallback: str) -> tuple[str, str]:
    kv = _kw(inner)
    name = fallback
    if "name" in kv:
        strs = _strings(kv["name"])
        if strs:
            name = strs[0].split()[0]
    doc = ""
    for key in ("description", "header", "descriptionKey"):
        if key in kv:
            strs = _strings(kv[key])
            if strs:
                doc = strs[0]
                break
    # description = {"..."} or {"a", "b"}
    if not doc and "description" in kv:
        strs = _strings(kv["description"])
        if strs:
            doc = strs[0]
    return name, doc


def _sub_types(inner: str) -> list[str]:
    kv = _kw(inner)
    raw = kv.get("subcommands", inner if "subcommands" not in kv and ".class" in inner else "")
    names: list[str] = []
    for m in re.finditer(r"(\w+)\s*(?:\.\s*class|::\s*class)", raw):
        names.append(m.group(1))
    return names


def _option_flag(inner: str, param_name: str = "", doc: str = "") -> Node | None:
    kv = _kw(inner)
    names: list[str] = []
    if "names" in kv:
        names = _strings(kv["names"])
        # also {'-y', "--yes"} already from strings; bare tokens?
        if not names:
            names = re.findall(r"--?\w[\w-]*", kv["names"])
    else:
        names = _strings(inner)
    long, short = "", ""
    for n in names:
        n = n.split()[0]
        if n.startswith("--"):
            long = n
        elif n.startswith("-") and not n.startswith("--"):
            short = n
    if not long and not short:
        if param_name:
            long = "--" + _kebab(param_name)
        else:
            return None
    attrs = (("short", short),) if short else ()
    typ = ""
    if "arity" in kv:
        typ = "arity=" + kv["arity"].strip().strip('"')
    if not doc:
        strs = _strings(kv.get("description", ""))
        if strs:
            doc = strs[0]
    return Node(Kind.FLAG, long or short, sig=typ, doc=doc, attrs=attrs)


def _param_flag(inner: str, param_name: str = "", doc: str = "") -> Node | None:
    kv = _kw(inner)
    label = ""
    if "paramLabel" in kv:
        strs = _strings(kv["paramLabel"])
        if strs:
            label = strs[0]
    name = label or _kebab(param_name) or "arg"
    return Node(Kind.FLAG, name, doc=doc)


def _flags_from_anns(anns: list[tuple[str, str]], param_name: str = "", doc: str = "") -> list[Node]:
    out: list[Node] = []
    for name, inner in anns:
        if name == "Option":
            f = _option_flag(inner, param_name, doc)
            if f:
                out.append(f)
        elif name == "Parameters":
            f = _param_flag(inner, param_name, doc)
            if f:
                out.append(f)
    return out


def _body_fields(s, o: int, close: int) -> list[Node]:
    d = s.depth_at(o) + 1
    out: list[Node] = []
    seen: set[str] = set()
    for k in line_starts(s, o + 1, close, d):
        if s.code[k:].lstrip().startswith("@"):
            continue
        # skip methods: a '(' on this line before ';' that's a method
        line_end = s.code.find("\n", k)
        line_end = len(s.code) if line_end < 0 else line_end
        chunk = s.code[k:line_end]
        if "(" in chunk and not chunk.strip().startswith("@"):
            # could still be a field with generic; method-ish if ends with ) or { 
            if re.search(r"\w+\s*\(", chunk) and "class " not in chunk:
                # method start; its @Command is handled elsewhere
                continue
        anns = _ann_list(s, _doc_anchor(s, k), k + 1)
        # param/field name: last ident before : or ; or =
        ident = ""
        tm = re.search(r"(?:var|val|lateinit\s+var)?\s*(\w+)\s*(?:[:;=]|//|$)", s.nc[k:line_end])
        if tm:
            ident = tm.group(1)
        doc = doc_before(s, _doc_anchor(s, k))
        for f in _flags_from_anns(anns, ident, doc):
            if f.name not in seen:
                seen.add(f.name)
                out.append(f)
    return out


def _method_commands(s, o: int, close: int, parent: str) -> list[Node]:
    d = s.depth_at(o) + 1
    out: list[Node] = []
    for k in line_starts(s, o + 1, close, d):
        anns = _ann_list(s, _doc_anchor(s, k), min(close, k + 200))
        cmd_inner = next((inner for name, inner in anns if name == "Command"), None)
        if cmd_inner is None and not any(n == "Command" for n, _ in anns):
            continue
        if cmd_inner is None:
            cmd_inner = ""
        # need a method name
        window = s.code[k:close]
        fm = _FUN.search(window) or _JMETHOD.search(window)
        if not fm:
            continue
        # only if this method starts near k (same method, not a later one)
        if fm.start() > 400:
            continue
        fallback = fm.group(1)
        name, about = _name_of(cmd_inner, fallback)
        doc = about or doc_before(s, _doc_anchor(s, k))
        # parameter flags: from the method signature parens
        p = s.code.find("(", k + fm.start())
        if p < 0 or p > close:
            continue
        e = match_paren(s.code, p)
        flags: list[Node] = []
        seen: set[str] = set()
        # split params at depth 0 commas
        inner = s.nc[p + 1:e]
        # include annotations on params
        for part in _split_commas(inner):
            pa = re.findall(r"@(\w+)(\([^)]*\))?", part)
            ident_m = re.search(r"(\w+)\s*(?::[^=]+)?$", part.replace("\n", " "))
            ident = ident_m.group(1) if ident_m else ""
            anns_p = []
            # better parse @Option(...) with match - use simple
            i = 0
            dummy = type("S", (), {})()
            # reuse _flags from reconstructed
            for mn, inn in re.findall(r"@(Option|Parameters)\s*(\([^)]*\))?", part):
                inn2 = inn[1:-1] if inn.startswith("(") else inn
                anns_p.append((mn, inn2))
            for f in _flags_from_anns(anns_p, ident):
                if f.name not in seen:
                    seen.add(f.name)
                    flags.append(f)
        full = f"{parent} {name}".strip()
        out.append(Node(Kind.COMMAND, full, doc=doc, children=tuple(flags)))
    return out


def _commands(s) -> list[Node]:
    classes: list[tuple[str, str, str, int, int, list[str]]] = []
    # typ, cmdname, doc, body_open, close, sub_types
    for k in line_starts(s, 0, len(s.code), 0):
        m = _CLASS.match(s.code, k) if s.code.startswith("class", k) or re.match(r"(?:public|protected|private|internal|open|abstract|data|sealed|final|static|\s)*class\s+", s.code[k:]) else None
        if not m:
            # try search from k if modifiers precede
            m = re.match(r"(?:[\w@.]+\s+)*class\s+(\w+)", s.code[k:])
            if m:
                typ = m.group(1)
                cls_at = k + m.start()
            else:
                continue
        else:
            typ = m.group(1) if m.lastindex else m.group(0)
            # fix
            mm = re.search(r"\bclass\s+(\w+)", s.code[k:k+200])
            if not mm:
                continue
            typ = mm.group(1)
            cls_at = k
        lo = _doc_anchor(s, k)
        anns = _ann_list(s, lo, k + 80)
        cmd = next(((n, i) for n, i in anns if n == "Command"), None)
        if not cmd:
            continue
        o = find_open(s.code, k, stops=";")
        if o < 0:
            continue
        close = match_brace(s.code, o)
        name, about = _name_of(cmd[1], typ)
        doc = about or doc_before(s, lo)
        subs = _sub_types(cmd[1])
        classes.append((typ, name, doc, o, close, subs))

    by_typ = {typ: rec for typ, *rec in [(c[0], c) for c in classes]}
    child_typs = {t for rec in classes for t in rec[5]}
    out: list[Node] = []
    seen: set[str] = set()

    def add(n: Node) -> None:
        if n.name not in seen:
            seen.add(n.name)
            out.append(n)

    for typ, name, doc, o, close, subs in classes:
        if typ in child_typs:
            continue  # emit under parent only
        flags = _body_fields(s, o, close)
        add(Node(Kind.COMMAND, name, doc=doc, children=tuple(flags)))
        for meth in _method_commands(s, o, close, name):
            add(meth)
        for st in subs:
            rec = next((c for c in classes if c[0] == st), None)
            if not rec:
                continue
            _, sname, sdoc, so, sc, _ss = rec
            sflags = _body_fields(s, so, sc)
            add(Node(Kind.COMMAND, f"{name} {sname}", doc=sdoc, children=tuple(sflags)))
            for meth in _method_commands(s, so, sc, f"{name} {sname}"):
                add(meth)
    # unreferenced Command classes (already skipped if in child_typs; if a class is
    # not a child and already added). Classes only listed as children were skipped.
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"@Command", b"@Option", b"@Parameters", b"picocli")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), _lang_of(src.path))
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in _commands(s)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class JavaCliExtractor:
    name: ClassVar[str] = "javacli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".java")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []


class KotlinCliExtractor:
    name: ClassVar[str] = "kotlincli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".kt")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
