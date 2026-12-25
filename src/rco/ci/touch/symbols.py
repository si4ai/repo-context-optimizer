from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping, Sequence
from rco.ci import affected, nodes
from rco.core import gitread, imports, textio
from rco.core.reader import BaseReader
from rco.core.output import Exit, UsageError, counted

from .model import SymbolDef, MatchedSymbol, AmbiguousSymbol

def load_symbols(symbols: Sequence[str], from_file: Path | None) -> list[str]:
    """Join positional symbols and optional --from-file lines."""
    out = [s.strip() for s in symbols if s.strip()]
    if from_file is not None:
        if not from_file.is_file():
            raise UsageError(f"symbols file not found: {from_file}")
        for raw in textio.decode_outside(textio.read_outside(from_file)).splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                out.append(line)
    if not out:
        raise UsageError("give at least one symbol name (or --from-file FILE)")
    return out


def _index_defs(head_src: Mapping[str, bytes], py_paths: Sequence[str],
                roots: frozenset[str]) -> list[SymbolDef]:
    defs: list[SymbolDef] = []
    for p in py_paths:
        m = nodes.parse_in(head_src, p, roots)
        if m is None:
            continue
        imp = nodes._import_path(p, roots)
        for key, u in m.units.items():
            if key.startswith("def:"):
                sym = key.removeprefix("def:")
                kind = "method" if "." in sym else "function"
                defs.append(SymbolDef(p, sym, kind, key, imp, u))
            elif key.startswith("class:"):
                sym = key.removeprefix("class:")
                defs.append(SymbolDef(p, sym, "class", key, imp, u))
            elif key.startswith("assign:"):
                for sym in sorted(u.binds):
                    defs.append(SymbolDef(p, sym, "assign", key, imp, u))
    return defs


# Terraform block kinds whose bare label can repeat in one module (a variable and an
# output may share a name). Each gets a kind-qualified alias so a query can name one.
_TF_ALIAS = {"variable": ("variable", "var"), "output": ("output",)}


def _walk_extracted(path: str, items: Sequence, prefix: str, out: list[SymbolDef]) -> None:
    from rco.core.model import CONTAINERS, Kind
    for node in items:
        if node.kind in CONTAINERS or node.kind == Kind.FILE:
            _walk_extracted(path, node.children, prefix, out)
            continue
        sym = f"{prefix}.{node.name}" if prefix else node.name
        if sym:
            key = f"ext:{node.kind.value}:{sym}"
            out.append(SymbolDef(path, sym, node.kind.value, key, None, None))
            block = dict(node.attrs).get("kind", "") if not prefix else ""
            for alias in _TF_ALIAS.get(block, ()):
                # same unit_key: the alias is the same definition, not a second one
                out.append(SymbolDef(path, f"{alias}.{node.name}", node.kind.value, key, None, None))
        if node.children:
            _walk_extracted(path, node.children, sym, out)


class _SqlDefsReader(BaseReader):
    """The view of a SQL file that is its schema symbols for touch, kept by blob id."""

    name = "touch_sql_defs"
    code = ("rco.ci.touch",)

    def build(self, path: str, data: bytes) -> list[list[str]]:
        from rco.core.model import SourceFile
        from rco.extract import EXTRACTORS
        from rco.registry import LANGUAGES
        registered = {e.name for lang in LANGUAGES for e in (lang.extractor, *lang.extractors)}
        ex = next(x for x in EXTRACTORS if x.claims(path) and x.name not in registered)
        defs: list[SymbolDef] = []
        _walk_extracted(path, ex.extract(SourceFile(path=path, blob="", data=data)), "", defs)
        return [[d.symbol, d.kind, d.unit_key] for d in defs]


def _index_sql_defs(repo: Path, entries: Sequence, head_src: Mapping[str, bytes]) -> list[SymbolDef]:
    """Index SQL schema objects (tables, views, columns, indexes, procedures) for touch.

    SQL has an extractor but is not a registry language yet, so its files are not in
    `head_src`. The symbols are a view kept by blob id in the facts store, so a warm run
    reads no SQL blob, and a cold run reads each one once. Once SQL joins the registry,
    its files are in `head_src`, the regular extracted index covers them, and this adds
    nothing.
    """
    from rco.core.sources import Sources
    todo = [e for e in entries if e.path.lower().endswith(".sql") and e.path not in head_src
            and e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    if not todo:
        return []
    blobs = Sources(repo, todo)
    got = blobs.reader.like(_SqlDefsReader).get(blobs, sorted(e.path for e in todo))
    return [SymbolDef(p, sym, kind, key, None, None)
            for p in sorted(got) for sym, kind, key in got[p]]


def _index_extracted_defs(head_src: Mapping[str, bytes], other_paths: Sequence[str]) -> list[SymbolDef]:
    from rco.core.model import SourceFile
    from rco.registry import lang_of, pick
    defs: list[SymbolDef] = []
    for p in other_paths:
        lang = lang_of(p)
        if not lang:
            continue
        data = head_src.get(p)
        if data is None:
            continue
        spec = pick(lang)
        src = SourceFile(path=p, blob="", data=data)
        _walk_extracted(p, spec.extractor.extract(src), "", defs)
    return defs


_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _member_dots(name: str) -> str:
    """Write language member separators as dots: Rust/PHP `Class::method` and Ruby `Class#method`."""
    return name.replace("::", ".").replace("#", ".")


def _split_query(query: str) -> tuple[str | None, str]:
    """Split `path:name` or `module:name` into (qualifier, name).

    A single `:` that qualifies a file or module is split before `::`, so
    `src/foo.rs:MyStruct::my_method` keeps the path as the qualifier. A Windows drive
    colon (`C:\\src\\foo.rs:name`) is part of the path, not a qualifier separator.
    A bare `Class::method` still splits on `::` (the caller falls back to `Class.method`
    when the left side names no file or module). The name is returned with `::` and `#`
    member separators written as dots.
    """
    q = query.strip()
    start = 2 if _DRIVE_RE.match(q) else 0
    i = start
    while i < len(q):
        if q[i] == ":":
            if q.startswith("::", i):
                i += 2
                continue
            return q[:i].strip(), _member_dots(q[i + 1:].strip())
        i += 1
    if "::" in q:
        qual, name = q.split("::", 1)
        return qual.strip(), name.strip()
    return None, _member_dots(q)


def _matches_qualifier(defn: SymbolDef, qual: str) -> bool:
    norm = qual.removeprefix("./")
    return defn.file == norm or defn.import_path == qual


def _resolve_queries(queries: Sequence[str], defs: Sequence[SymbolDef]):
    matched: list[MatchedSymbol] = []
    unmatched: list[str] = []
    ambiguous: list[AmbiguousSymbol] = []
    for q in queries:
        qual, name = _split_query(q)
        pool = [d for d in defs if _matches_qualifier(d, qual)] if qual is not None else defs
        # when `::` is a language member separator (e.g. Rust `MemoryStore::find_by_id`)
        # rather than a file/module qualifier, fall back to matching `Class.method`.
        if qual is not None and not pool and "::" in q:
            dotted = q.replace("::", ".").strip()
            pool = list(defs)
            name = dotted
        if "." in name:
            hits = [d for d in pool if d.symbol == name]
            if not hits and name.count(".") >= 2:
                tail = ".".join(name.rsplit(".", 2)[-2:])
                hits = [d for d in pool if d.symbol == tail]
        else:
            hits = [d for d in pool if d.symbol == name]
            if not hits:
                hits = [d for d in pool if d.kind == "method" and d.symbol.rsplit(".", 1)[-1] == name]
            if not hits:
                # paragraphs and data items are indexed under their program
                # (PAY.CALC-TOTAL), so a bare paragraph or item name matches the leaf
                # of a nested procedure or field.
                hits = [d for d in pool if d.kind in ("procedure", "field")
                        and "." in d.symbol and d.symbol.rsplit(".", 1)[-1] == name]
        # Drop duplicate (file, symbol, unit_key)
        seen_keys: set[tuple[str, str, str]] = set()
        uniq: list[SymbolDef] = []
        for h in sorted(hits, key=lambda d: (d.file, d.symbol, d.unit_key)):
            k = (h.file, h.symbol, h.unit_key)
            if k not in seen_keys:
                seen_keys.add(k)
                uniq.append(h)
        if not uniq:
            unmatched.append(q)
        elif len(uniq) == 1:
            matched.append(MatchedSymbol(q, uniq[0]))
        else:
            ambiguous.append(AmbiguousSymbol(q, tuple(uniq)))
    return tuple(matched), tuple(unmatched), tuple(ambiguous)


def _unit_label(key: str) -> tuple[str, str]:
    if key.startswith("def:"):
        sym = key.removeprefix("def:")
        return sym, ("method" if "." in sym else "function")
    if key.startswith("class:"):
        return key.removeprefix("class:"), "class"
    if key.startswith("assign:"):
        return key.removeprefix("assign:"), "assign"
    return key, "unit"
