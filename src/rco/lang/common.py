"""Tree helpers every language extractor shares (no LLM, no deps).

A deterministic scanner (rco.lang.engine) masks comments and strings and
tracks brace depth; declarations are read at the top level only (plus the
body of a top-level IIFE in JS scripts). Bodies are dropped. Each file is
one SRCMODULE node with a lang attr; its children follow the Python
extractor's kinds: CLASS (with a kind attr: class, interface, type, enum,
struct, trait, impl, alias), FUNCTION, METHOD, FIELD, CONSTANT, EXPORT.
The doc is the first line of the comment right above a declaration, or of
the file's leading comment for the SRCMODULE.
"""
from __future__ import annotations

import hashlib
import os
import re

from rco.core import textio
from rco.lang.engine import Scan, header_doc
from rco.core.model import Kind, Node, SourceFile
from rco.core.module_name import file_module, stamp_module

VALUE_MAX = 80


def is_public(name: str) -> bool:
    """A name with no leading underscore, or a dunder: part of the public contract."""
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _text(src: SourceFile) -> str:
    return textio.decode_outside(src.data, strip_bom=True)


def _value(s: Scan, a: int, b: int, bare: bool = False) -> str:
    v = s.nc[a:b].strip().rstrip(";,").strip()
    v = re.sub(r"\s+", " ", v)
    if not v or len(v) > VALUE_MAX or "\n" in v:
        return "..."
    if bare and re.fullmatch(r"[\w./:@%+,=-]+", v):
        return v
    if re.fullmatch(r"-?\d[\w.]*|true|false|null|nil|None|undefined|\"[^\"]*\"|'[^']*'|`[^`$]*`", v):
        return v
    return "..."


def _container(src: SourceFile, lang: str, s: Scan, kids: list[Node],
               attrs: list[tuple[str, str]] | None = None) -> list[Node]:
    a = [("lang", lang)] + list(attrs or [])
    mod = file_module(src.path, header_doc(s))
    return stamp_module([Node(Kind.SRCMODULE, src.path, src.path, doc=header_doc(s),
                 attrs=tuple(sorted(a)), children=tuple(kids))], mod)


def _merge(nodes: list[Node]) -> list[Node]:
    """Merge CLASS nodes of the same name (Go methods, Rust impl blocks)."""
    out: list[Node] = []
    idx: dict[str, int] = {}
    for n in nodes:
        if n.kind is Kind.CLASS and n.name in idx:
            i = idx[n.name]
            old = out[i]
            base = old if dict(old.attrs).get("kind") != "impl" else n
            other = n if base is old else old
            attrs = dict(base.attrs)
            for k, v in other.attrs:
                if k == "trait":
                    attrs[k] = ", ".join(sorted(set(filter(None, (attrs.get(k, "") + ", " + v)
                                                           .split(", ")))))
            out[i] = Node(Kind.CLASS, base.name, sig=base.sig, doc=base.doc or other.doc,
                          attrs=tuple(sorted(attrs.items())),
                          children=base.children + other.children)
        else:
            if n.kind is Kind.CLASS:
                idx[n.name] = len(out)
            out.append(n)
    return out


def _stmt_end(s: Scan, i: int) -> int:
    """End of a statement starting at i: the ; or newline at bracket depth 0."""
    d = 0
    for j in range(i, len(s.code)):
        ch = s.code[j]
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d -= 1
            if d < 0:
                return j
        elif d == 0 and ch in ";\n":
            if ch == "\n" and j + 1 < len(s.code) and s.code[j + 1:].lstrip(" \t")[:1] in ".?:|&+":
                continue
            return j
    return len(s.code)


def files_signature(root: str, skip: tuple[str, ...] = (".git",), limit: int = 50000) -> str | None:
    """A directory's files by path, size and modification time (a hash), or None past `limit`
    files: a package or gem checked out outside the git tree, whose edits git does not see."""
    h = hashlib.sha256()
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip)
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            count += 1
            if count > limit:
                return None
            h.update(textio.encode_outside(f'{os.path.relpath(p, root)} {st.st_size} {st.st_mtime_ns}\n'))
    return h.hexdigest()
