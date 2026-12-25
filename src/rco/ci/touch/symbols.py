from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence
from rco.ci import affected, nodes
from rco.core import gitread, imports, textio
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


def _walk_extracted(path: str, items: Sequence, prefix: str, out: list[SymbolDef]) -> None:
    from rco.core.model import CONTAINERS, Kind
    for node in items:
        if node.kind in CONTAINERS or node.kind == Kind.FILE:
            _walk_extracted(path, node.children, prefix, out)
            continue
        sym = f"{prefix}.{node.name}" if prefix else node.name
        if sym:
            out.append(SymbolDef(path, sym, node.kind.value, f"ext:{node.kind.value}:{sym}", None, None))
        if node.children:
            _walk_extracted(path, node.children, sym, out)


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


def _split_query(query: str) -> tuple[str | None, str]:
    if "::" in query:
        qual, name = query.split("::", 1)
        return qual.strip(), name.strip()
    if ":" in query:
        qual, name = query.split(":", 1)
        return qual.strip(), name.strip()
    return None, query.strip()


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
