from __future__ import annotations

import re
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
