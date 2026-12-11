"""CLI commands and flags for clap Parser structs and Command::new (tree-contract section 6).

Read from one file, nothing compiled or run. A `#[derive(Parser)]` struct
is a COMMAND named by `#[command(name = "...")]` or the kebab-case struct
name. A `#[derive(Subcommand)]` enum's variants are subcommands (`shop serve`
when a Parser in the same file has a `#[command(subcommand)]` field of that
enum type). `#[arg(short, long)]` fields and tuple-variant `Args` structs
are FLAG children. `Command::new("shop")` with `.arg(Arg::new(...))` and
`.subcommand(Command::new(...))` is the same shape. A file that names none
of clap, Parser, Subcommand or Command::new gives no nodes.
A flag declared by its own trait, `impl Flag for Name` with
`fn name_long(&self) -> &'static str { "long-name" }` (ripgrep's shape), is a
FLAG node named `--long-name`, with `negated` when `name_negated` returns
`Some("...")` (card 1544).
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import (doc_before, find_open, line_starts, match_brace, match_paren,
                             scan)
from rco.core.model import Kind, Node, SourceFile

_STR = re.compile(r'"(?:\\.|[^"\\])*"')
_CHAR = re.compile(r"'([^'\\]|\\.)'")
_CMD_NEW = re.compile(r"(?:clap::)?Command::new\s*\(")
_ARG_NEW = re.compile(r"(?:clap::)?Arg::new\s*\(")
_STRUCT = re.compile(r"(?:pub(?:\s*\([^)]*\))?\s+)?struct\s+(\w+)")
_ENUM = re.compile(r"(?:pub(?:\s*\([^)]*\))?\s+)?enum\s+(\w+)")
_DERIVE = re.compile(r"#\[derive\(([^)]*)\)\]")
_FIELD = re.compile(r"(?:pub(?:\s*\([^)]*\))?\s+)?(\w+)\s*:\s*")
_VARIANT = re.compile(r"(\w+)\s*([,({])")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _kebab(name: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name).replace("_", "-").lower()


def _strings(text: str) -> list[str]:
    return [m.group(0)[1:-1] for m in _STR.finditer(text)]


def _doc_anchor(s, k: int) -> int:
    ls = s.text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = s.text.rfind("\n", 0, ls - 1) + 1
        if not s.code[prev:ls].strip().startswith("#["):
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


def _kw(inner: str) -> tuple[set[str], dict[str, str]]:
    """Bare flags and name=value pairs from a #[command(...)] / .arg(...) inner."""
    flags: set[str] = set()
    kv: dict[str, str] = {}
    for part in _split_commas(inner):
        if not part:
            continue
        if "=" in part:
            k, _, v = part.partition("=")
            k, v = k.strip(), v.strip()
            strs = _strings(v)
            if strs:
                kv[k] = strs[0]
            else:
                ch = _CHAR.search(v)
                kv[k] = ch.group(1) if ch else v
        else:
            ident = _IDENT.match(part)
            if ident:
                flags.add(ident.group(0))
    return flags, kv


def _attr_list(s, lo: int, hi: int) -> list[tuple[str, str]]:
    """(attr name, inner text from s.nc) for each #[...] between lo and hi."""
    out: list[tuple[str, str]] = []
    i = lo
    code = s.code
    while True:
        j = code.find("#[", i, hi)
        if j < 0:
            break
        k = j + 2
        m = _IDENT.match(code, k)
        if not m:
            i = j + 2
            continue
        p = m.end()
        while p < hi and code[p] in " \t":
            p += 1
        if p < hi and code[p] == "(":
            close = match_paren(code, p)
            out.append((m.group(0), s.nc[p + 1:close] if close > p else ""))
            i = (close + 1) if close >= p else p + 1
        else:
            out.append((m.group(0), ""))
            i = p
    return out


def _flag_from_arg(name: str, flags: set[str], kv: dict[str, str], typ: str = "",
                   doc: str = "") -> Node:
    long = kv.get("long", "")
    short = kv.get("short", "")
    if "long" in flags and not long:
        long = _kebab(name)
    if "short" in flags and not short:
        short = _kebab(name)[:1]
    if long and not long.startswith("-"):
        long = "--" + long
    if short and not short.startswith("-"):
        short = "-" + short[:1]
    if not long and not short:
        # positional
        return Node(Kind.FLAG, name, sig=typ, doc=doc)
    attrs = (("short", short),) if short else ()
    return Node(Kind.FLAG, long or short, sig=typ, doc=doc, attrs=attrs)


def _field_flag(s, k: int, close: int) -> Node | None:
    attrs = _attr_list(s, _doc_anchor(s, k), k)
    # k may be on #[arg] line; the field name is on this line or the next
    span = s.code[k:close]
    fm = _FIELD.search(span)
    if not fm:
        return None
    # skip the subcommand slot
    names = {a[0] for a in attrs}
    inners = {a[0]: a[1] for a in attrs}
    if any("subcommand" in _kw(inner)[0] or "subcommand" in _kw(inner)[1]
           for name, inner in attrs if name in ("command", "clap")):
        return None
    if "command" in names and "subcommand" in inners.get("command", ""):
        return None
    name = fm.group(1)
    if name in ("self", "crate"):
        return None
    typ_start = k + fm.end()
    typ_end = typ_start
    d = 0
    for j in range(typ_start, close):
        ch = s.code[j]
        if ch in "([{<":
            d += 1
        elif ch in ")]}>":
            d = max(0, d - 1)
        elif ch in ",\n" and d == 0:
            typ_end = j
            break
    typ = s.nc[typ_start:typ_end].strip().rstrip(",").strip()
    merged_flags: set[str] = set()
    merged_kv: dict[str, str] = {}
    for an, inner in attrs:
        if an in ("arg", "clap", "option"):
            f, kv = _kw(inner)
            merged_flags |= f
            merged_kv.update(kv)
    doc = doc_before(s, _doc_anchor(s, k))
    return _flag_from_arg(name, merged_flags, merged_kv, typ=typ, doc=doc)


def _derive_kinds(s, lo: int, hi: int) -> set[str]:
    kinds: set[str] = set()
    for m in _DERIVE.finditer(s.code, lo, hi):
        inner = s.nc[m.start():m.end()]
        for part in re.split(r"[,\s]+", inner.strip("#[derive()]").replace("clap::", "")):
            if part in ("Parser", "Subcommand", "Args"):
                kinds.add(part)
    # also check raw
    block = s.nc[lo:hi]
    for name in ("Parser", "Subcommand", "Args"):
        if re.search(r"\b" + name + r"\b", block):
            # only if it's in a derive
            pass
    for name, inner in _attr_list(s, lo, hi):
        if name == "derive":
            for part in re.split(r"[,\s]+", inner.replace("clap::", "")):
                if part in ("Parser", "Subcommand", "Args"):
                    kinds.add(part)
    return kinds


def _command_meta(s, lo: int, hi: int, fallback: str) -> tuple[str, str]:
    name, about = _kebab(fallback), ""
    for an, inner in _attr_list(s, lo, hi):
        if an in ("command", "clap"):
            flags, kv = _kw(inner)
            if "name" in kv:
                name = kv["name"].split()[0]
            if "about" in kv:
                about = kv["about"]
    return name, about


def _struct_fields(s, body_open: int) -> list[Node]:
    close = match_brace(s.code, body_open)
    if close < 0:
        return []
    d = s.depth_at(body_open) + 1
    out: list[Node] = []
    seen: set[str] = set()
    for k in line_starts(s, body_open + 1, close, d):
        if s.code[k:].lstrip().startswith("#["):
            continue
        f = _field_flag(s, k, close)
        if f and f.name not in seen:
            seen.add(f.name)
            out.append(f)
    return out


def _variant_body_flags(s, k: int, typ_map: dict[str, list[Node]]) -> list[Node]:
    rest = s.code[k:]
    m = _VARIANT.match(rest.lstrip())
    if not m:
        return []
    # k may include whitespace; find match start
    at = k + rest.find(m.group(0))
    punct = m.group(2)
    if punct == "{":
        o = at + rest.find(m.group(0)) + len(m.group(1))
        # find { after name
        o = s.code.find("{", at)
        return _struct_fields(s, o) if o >= 0 else []
    if punct == "(":
        o = s.code.find("(", at)
        close = match_paren(s.code, o)
        inner = s.nc[o + 1:close].strip()
        # Build(BuildArgs) or (verbose: bool)
        ident = _IDENT.match(inner)
        if ident and ident.group(0)[0].isupper() and ident.end() == len(inner):
            return list(typ_map.get(ident.group(0), []))
        # unnamed or typed fields: skip typed-tuple unless they look like flags? v1 skip
        return []
    return []


def _derive_commands(s) -> list[Node]:
    parsers: list[tuple[str, str, str, int, int]] = []  # typ, name, doc, body_open, field_close
    subs: dict[str, list[tuple[str, str, list[Node]]]] = {}  # enum typ -> (cmd, doc, flags)
    typ_flags: dict[str, list[Node]] = {}  # Args structs
    sub_field: dict[str, str] = {}  # parser typ -> enum typ

    for k in line_starts(s, 0, len(s.code), 0):
        sm = _STRUCT.match(s.code, k)
        if not sm:
            continue
        lo = _doc_anchor(s, k)
        if "Args" not in _derive_kinds(s, lo, sm.end()):
            continue
        o = find_open(s.code, sm.end(), stops=";")
        if o >= 0:
            typ_flags[sm.group(1)] = _struct_fields(s, o)

    for k in line_starts(s, 0, len(s.code), 0):
        sm = _STRUCT.match(s.code, k) or _ENUM.match(s.code, k)
        if not sm:
            continue
        typ = sm.group(1)
        is_enum = bool(_ENUM.match(s.code, k))
        lo = _doc_anchor(s, k)
        kinds = _derive_kinds(s, lo, sm.end())
        if not kinds:
            continue
        o = find_open(s.code, sm.end(), stops=";")
        if o < 0:
            continue
        close = match_brace(s.code, o)
        doc = doc_before(s, lo)
        if "Args" in kinds and not is_enum:
            typ_flags[typ] = _struct_fields(s, o)
        if "Parser" in kinds and not is_enum:
            name, about = _command_meta(s, lo, sm.end(), typ)
            doc = about or doc
            parsers.append((typ, name, doc, o, close))
            # which field is the subcommand?
            d = s.depth_at(o) + 1
            for fk in line_starts(s, o + 1, close, d):
                attrs = _attr_list(s, _doc_anchor(s, fk), close)
                if any(an in ("command", "clap") and "subcommand" in inner
                       for an, inner in attrs):
                    fm = _FIELD.search(s.code[fk:close])
                    if fm:
                        # type after colon
                        after = s.nc[fk + fm.end():close]
                        tm = _IDENT.match(after.strip())
                        if tm:
                            sub_field[typ] = tm.group(0)
        if "Subcommand" in kinds and is_enum:
            variants: list[tuple[str, str, list[Node]]] = []
            d = s.depth_at(o) + 1
            for vk in line_starts(s, o + 1, close, d):
                line = s.code[vk:s.code.find("\n", vk) if s.code.find("\n", vk) >= 0 else close]
                if line.lstrip().startswith("#["):
                    continue
                vm = _VARIANT.search(line)
                if not vm or not vm.group(1)[:1].isupper():
                    continue
                vlo = _doc_anchor(s, vk)
                vname, about = _command_meta(s, vlo, vk + vm.end(), vm.group(1))
                vdoc = about or doc_before(s, vlo)
                flags = _variant_body_flags(s, vk, typ_flags)
                variants.append((vname, vdoc, flags))
            subs[typ] = variants

    # attach Args now that typ_flags is full (second pass for tuple variants)
    for typ, variants in list(subs.items()):
        fixed = []
        for vname, vdoc, flags in variants:
            if not flags:
                # try again? already used typ_flags at first pass; typ_flags may have been
                # filled after the enum if Args comes later. Re-scan later below.
                pass
            fixed.append((vname, vdoc, flags))
        subs[typ] = fixed

    # if enum was before Args, refill tuple-variant flags
    # re-walk enums? simpler: if a variant has no flags, leave it; second fill:
    # We need the enum source positions. Skip: put typ_flags collection first by two-pass.

    out: list[Node] = []
    used_enums: set[str] = set()
    for typ, name, doc, o, close in parsers:
        flags = _struct_fields(s, o)
        enum_typ = sub_field.get(typ)
        out.append(Node(Kind.COMMAND, name, doc=doc, children=tuple(flags)))
        if enum_typ and enum_typ in subs:
            used_enums.add(enum_typ)
            for vname, vdoc, vflags in subs[enum_typ]:
                out.append(Node(Kind.COMMAND, f"{name} {vname}", doc=vdoc,
                                children=tuple(vflags)))
    for typ, variants in subs.items():
        if typ in used_enums:
            continue
        for vname, vdoc, vflags in variants:
            out.append(Node(Kind.COMMAND, vname, doc=vdoc, children=tuple(vflags)))
    return out


def _parse_arg_new(s, open_p: int) -> Node | None:
    close = match_paren(s.code, open_p)
    if close < open_p:
        return None
    strs = _strings(s.nc[open_p + 1:close])
    if not strs:
        return None
    name = strs[0]
    # chain after Arg::new(...)
    i = close + 1
    flags: set[str] = set()
    kv: dict[str, str] = {}
    typ = ""
    doc = ""
    while True:
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        if i >= len(s.code) or s.code[i] != ".":
            break
        m = re.match(r"\.(\w+)\s*\(", s.code[i:])
        if not m:
            break
        p = i + m.end() - 1
        e = match_paren(s.code, p)
        if e < p:
            break
        meth = m.group(1)
        inner = s.nc[p + 1:e]
        strs = _strings(inner)
        ch = _CHAR.search(inner)
        if meth == "long":
            kv["long"] = strs[0] if strs else inner.strip().strip("\"'")
        elif meth == "short":
            kv["short"] = ch.group(1) if ch else (strs[0] if strs else inner.strip().strip("\"'"))
        elif meth in ("help", "about"):
            doc = strs[0] if strs else doc
        elif meth in ("value_name",):
            typ = strs[0] if strs else typ
        elif meth == "action":
            if "SetTrue" in inner or "Count" in inner:
                typ = typ or "action=store_true"
        i = e + 1
    if "long" in kv or "short" in kv:
        flags.add("long") if "long" in kv else None
        flags.add("short") if "short" in kv else None
    return _flag_from_arg(name, flags, kv, typ=typ, doc=doc)


def _parse_command_new(s, open_p: int, used: set[int], root: str = "") -> tuple[list[Node], int]:
    """Return commands from this Command::new(...) chain and the end index."""
    close = match_paren(s.code, open_p)
    if close < open_p:
        return [], open_p
    used.add(open_p)
    strs = _strings(s.nc[open_p + 1:close])
    if not strs:
        return [], close + 1
    name = strs[0].split()[0]
    full = f"{root} {name}".strip() if root else name
    doc = ""
    flags: list[Node] = []
    kids: list[Node] = []
    i = close + 1
    while True:
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        if i >= len(s.code) or s.code[i] != ".":
            break
        m = re.match(r"\.(\w+)\s*\(", s.code[i:])
        if not m:
            break
        p = i + m.end() - 1
        e = match_paren(s.code, p)
        if e < p:
            break
        meth = m.group(1)
        inner_code_start = p
        if meth in ("about", "help"):
            strs = _strings(s.nc[p + 1:e])
            if strs:
                doc = strs[0]
        elif meth == "arg":
            am = _ARG_NEW.search(s.code, p, e + 1)
            if am:
                f = _parse_arg_new(s, am.end() - 1)
                if f:
                    flags.append(f)
        elif meth == "subcommand":
            cm = _CMD_NEW.search(s.code, p, e + 1)
            if cm:
                sub, _ = _parse_command_new(s, cm.end() - 1, used, root=full)
                kids.extend(sub)
        i = e + 1
        _ = inner_code_start
    seen: set[str] = set()
    uniq = []
    for f in flags:
        if f.name not in seen:
            seen.add(f.name)
            uniq.append(f)
    return [Node(Kind.COMMAND, full, doc=doc, children=tuple(uniq)), *kids], i


def _builder_commands(s) -> list[Node]:
    used: set[int] = set()
    out: list[Node] = []
    for m in _CMD_NEW.finditer(s.code):
        open_p = m.end() - 1
        if open_p in used:
            continue
        nodes, _ = _parse_command_new(s, open_p, used)
        out.extend(nodes)
    return out


_IMPL_FLAG = re.compile(r"\bimpl\s+(?:\w+::)*Flag\s+for\s+\w+[^{;]*\{")
_NAME_LONG = re.compile(r"\bfn\s+name_long\s*\([^)]*\)[^{;]*\{\s*\"([A-Za-z0-9][A-Za-z0-9_.-]*)\"")
_NAME_NEG = re.compile(r"\bfn\s+name_negated\s*\([^)]*\)[^{;]*\{\s*Some\(\s*\"([A-Za-z0-9][A-Za-z0-9_.-]*)\"")


def trait_flags(s) -> list[Node]:
    """FLAG nodes for flags declared by `impl Flag for ...` with a literal `name_long` (card 1544)."""
    code = s.code
    out: list[Node] = []
    seen: set[str] = set()
    for m in _IMPL_FLAG.finditer(code):
        open_b = m.end() - 1
        close = match_brace(code, open_b)
        body_code = code[open_b:close]
        body_text = s.text[open_b:close]
        # the literal is a string, blanked in code: find the fn in code, read the literal in text
        fn = re.search(r"\bfn\s+name_long\b", body_code)
        if not fn:
            continue
        lit = _NAME_LONG.search(body_text, fn.start())
        if not lit or lit.start() != fn.start():
            continue  # name_long without a literal body (the trait declaration)
        name = "--" + lit.group(1)
        if name in seen:
            continue
        seen.add(name)
        attrs: tuple[tuple[str, str], ...] = (("decl", "name_long"),)
        neg = _NAME_NEG.search(body_text)
        if neg:
            attrs += (("negated", "--" + neg.group(1)),)
        start = s.text.count("\n", 0, m.start()) + 1
        end = s.text.count("\n", 0, close) + 1
        out.append(Node(Kind.FLAG, name, sig="", attrs=attrs, line_begin=start, line_end=end))
    return out


def commands(s) -> list[Node]:
    out = _derive_commands(s) + _builder_commands(s) + trait_flags(s)
    seen: set[str] = set()
    uniq = []
    for n in out:
        if n.name not in seen:
            seen.add(n.name)
            uniq.append(n)
    return uniq


class RustCliExtractor:
    name: ClassVar[str] = "rustcli"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(".rs")

    def extract(self, src: SourceFile) -> list[Node]:
        data = src.data
        if not any(k in data for k in (b"clap", b"Parser", b"Subcommand", b"Command::new",
                                       b"name_long")):
            return []
        try:
            s = scan(textio.decode_outside(src.data), "rust")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children,
                         line_begin=n.line_begin, line_end=n.line_end)
                    for n in commands(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
