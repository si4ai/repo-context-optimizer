"""rco signal adapter implementing hybrid-classifier's FeatureAdapter / SignalProvider seam.

extracts multi-language structural signals from rco's registry extractors,
in-repo import graph, external import names, and language-agnostic code-shape
tokens while guaranteeing each source blob is read at most once per adapter.
"""
from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any, Iterator, Mapping, Sequence

from rco import extract as rco_extract
from rco import registry
from rco.concepts.items import ConceptItem
from rco.core import imports as core_imports
from rco.core import textio
from rco.core.model import CONTAINERS, Kind, Node, SourceFile
from rco.core.sources import Sources

_PATH_ROLE_PARTS: dict[str, tuple[str, ...]] = {
    "tests": ("test", "tests", "__tests__", "spec", "specs"),
    "fixtures": ("fixture", "fixtures", "testdata", "conftest.py"),
    "benchmarks": ("bench", "benches", "benchmark", "benchmarks", "perf"),
    "migrations": ("migration", "migrations", "alembic"),
    "cli": ("cli", "cmd", "commands", "bin"),
    "api": ("api", "routes", "endpoints", "views", "controllers"),
    "docs": ("doc", "docs", "documentation"),
    "build": ("setup.py", "pyproject.toml", "makefile", "dockerfile", "ci", "scripts"),
    "examples": ("example", "examples", "samples", "demo", "demos"),
}

_ASYNC_RE = re.compile(r"\b(?:async\s+(?:def|fn|func|function)|await\s+)")
_TEST_NAME_RE = re.compile(r"^(?:test_|Test[A-Z]|test[A-Z])")
_BENCH_NAME_RE = re.compile(r"^(?:bench_|Benchmark[A-Z]|bench[A-Z])")


def _iter_nodes(nodes: Sequence[Node]) -> Iterator[Node]:
    """depth-first walk over extracted rco Node trees."""
    for node in nodes:
        yield node
        if node.children:
            yield from _iter_nodes(node.children)


def _path_roles(path: str, *, is_test: bool = False) -> tuple[str, ...]:
    posix = PurePosixPath(path.replace("\\", "/"))
    parts = [p.lower() for p in posix.parts]
    stem = posix.name.lower()
    roles: set[str] = set()
    for role, markers in _PATH_ROLE_PARTS.items():
        if any(p in markers for p in parts) or stem in markers:
            roles.add(role)
    if is_test:
        roles.add("tests")
    return tuple(sorted(roles))


def shape_tokens_from_nodes(
    path: str,
    nodes: Sequence[Node],
    externals: Sequence[str] = (),
    *,
    is_test: bool = False,
    text: str = "",
) -> tuple[str, ...]:
    """return deterministic prefixed code-shape tokens from rco nodes, externals, and path."""
    toks: set[str] = set()
    for ext in externals:
        low = ext.strip().lower()
        if not low:
            continue
        toks.add(f"imp:{low}")
        root = low.split("/", 1)[0].split(".", 1)[0]
        if root:
            toks.add(f"imp:{root}")

    for role in _path_roles(path, is_test=is_test):
        toks.add(f"role:{role}")

    has_classes = False
    has_funcs = False
    has_methods = False
    has_routes = False
    has_tables = False
    has_commands = False
    has_async = False
    has_test_funcs = False
    has_bench_funcs = False
    has_decorators = False

    for node in _iter_nodes(nodes):
        kind = node.kind
        name = node.name
        sig = node.sig or ""

        if kind == Kind.CLASS:
            has_classes = True
        elif kind in (Kind.FUNCTION, Kind.PROCEDURE):
            has_funcs = True
        elif kind == Kind.METHOD:
            has_methods = True
        elif kind == Kind.ROUTE:
            has_routes = True
        elif kind in (Kind.TABLE, Kind.VIEW):
            has_tables = True
        elif kind == Kind.COMMAND:
            has_commands = True

        if kind not in CONTAINERS and kind != Kind.FILE:
            if _TEST_NAME_RE.match(name):
                has_test_funcs = True
            if _BENCH_NAME_RE.match(name):
                has_bench_funcs = True

        if sig.lstrip().startswith("async "):
            has_async = True

        for key, val in node.attrs:
            klow = key.lower()
            vlow = val.lower()
            if klow == "async" or "async" in vlow:
                has_async = True
            if klow in ("decorator", "decorators") or val.startswith("@"):
                has_decorators = True
                for part in val.split(","):
                    dec = part.strip().lstrip("@").split("(", 1)[0].strip().lower()
                    if dec:
                        toks.add(f"dec:{dec}")
            elif klow in ("base", "bases", "inherits", "extends", "implements"):
                for part in val.split(","):
                    base = part.strip().lower()
                    if base:
                        toks.add(f"base:{base}")

    if not has_async and text and _ASYNC_RE.search(text):
        has_async = True

    flag_map = (
        ("has_classes", has_classes),
        ("has_funcs", has_funcs),
        ("has_methods", has_methods),
        ("has_routes", has_routes),
        ("has_tables", has_tables),
        ("has_commands", has_commands),
        ("has_async", has_async),
        ("has_test_funcs", has_test_funcs),
        ("has_bench_funcs", has_bench_funcs),
        ("has_decorators", has_decorators),
    )
    for flag_name, active in flag_map:
        if active:
            toks.add(f"shape:{flag_name}")
    return tuple(sorted(toks))


@dataclass(frozen=True)
class FileSignals:
    """extracted deterministic structural signals for one repository file."""

    path: str
    lang: str
    blob_id: str
    symbol_names: tuple[str, ...]
    node_kinds: Mapping[str, int]
    in_repo_edges: tuple[str, ...]
    externals: tuple[str, ...]
    shape_tokens: tuple[str, ...]
    is_test: bool
    line_count: int


def _item_paths(item: Any) -> tuple[str, ...]:
    if isinstance(item, ConceptItem):
        return item.paths
    meta = getattr(item, "metadata", None) or {}
    if isinstance(meta, Mapping):
        raw_paths = meta.get("paths")
        if isinstance(raw_paths, (list, tuple)) and raw_paths:
            return tuple(sorted({PurePosixPath(str(p).replace("\\", "/")).as_posix() for p in raw_paths if p}))
        single = meta.get("path")
        if isinstance(single, str) and single:
            return (PurePosixPath(single.replace("\\", "/")).as_posix(),)
    item_id = getattr(item, "id", "")
    if isinstance(item_id, str) and item_id:
        return (PurePosixPath(item_id.replace("\\", "/")).as_posix(),)
    return ()


class RcoSignalAdapter:
    """pluggable FeatureAdapter / SignalProvider backed by rco's single-read sources.

    implements hybrid_classifier.features.FeatureAdapter:
    - adapter_id: str
    - to_text(item) -> str
    - extract_signals(items) -> list[dict[str, float]]
    - adapt_items(items) -> list[Item]

    each blob in sources is read at most once across all files, graph edges,
    externals, and worker threads.
    """

    adapter_id: str = "rco_signals"

    def __init__(
        self,
        sources: Mapping[str, bytes],
        *,
        paths: Sequence[str] | None = None,
        max_symbols: int = 32,
        max_edges: int = 24,
        max_tokens: int = 48,
    ) -> None:
        self._sources = sources
        self._all_paths: tuple[str, ...] = tuple(sorted(paths if paths is not None else sources.keys()))
        self._max_symbols = max_symbols
        self._max_edges = max_edges
        self._max_tokens = max_tokens
        self._lock = threading.Lock()
        self._bytes_cache: dict[str, bytes] = {}
        self._file_cache: dict[str, FileSignals] = {}
        self._graph: dict[str, tuple[str, ...]] | None = None
        self._externals: dict[str, tuple[str, ...]] | None = None

    def _ensure_graph_and_externals_locked(self) -> None:
        if self._graph is not None and self._externals is not None:
            return
        if not self._all_paths:
            self._graph = {}
            self._externals = {}
            return
        if isinstance(self._sources, Sources):
            self._sources.fetch(self._all_paths)
        self._graph = core_imports.file_graph(self._all_paths, self._sources)
        self._externals = core_imports.file_externals(self._all_paths, self._sources)

    def _read_bytes_locked(self, path: str) -> bytes:
        cached = self._bytes_cache.get(path)
        if cached is not None:
            return cached
        if path not in self._sources:
            self._bytes_cache[path] = b""
            return b""
        data = self._sources[path]
        self._bytes_cache[path] = data
        return data

    def _blob_id_for(self, path: str, data: bytes) -> str:
        if isinstance(self._sources, Sources) and path in self._sources:
            return self._sources.blob(path)
        return hashlib.sha256(data).hexdigest()[:16]

    def file_signals(self, path: str) -> FileSignals:
        """return cached FileSignals for path, extracting once via rco.registry."""
        norm = PurePosixPath(path.replace("\\", "/")).as_posix()
        with self._lock:
            existing = self._file_cache.get(norm)
            if existing is not None:
                return existing
            self._ensure_graph_and_externals_locked()
            raw = self._read_bytes_locked(norm)
            blob_id = self._blob_id_for(norm, raw)
            edges = (self._graph or {}).get(norm, ())
            exts = (self._externals or {}).get(norm, ())

        lang_name = registry.lang_of(norm)
        nodes: list[Node] = []
        is_test = False
        if lang_name:
            spec = registry.pick(lang_name)
            is_test = bool(spec.is_test(norm.split("/")))
            if raw:
                sf = SourceFile(norm, blob_id, raw)
                nodes.extend(spec.extractor.extract(sf))
                for extra in spec.extractors:
                    nodes.extend(extra.extract(sf))
        elif raw:
            sf = SourceFile(norm, blob_id, raw)
            for extractor in rco_extract.EXTRACTORS:
                if extractor.claims(norm):
                    if not lang_name:
                        lang_name = extractor.name
                    nodes.extend(extractor.extract(sf))

        text = textio.decode_outside(raw) if raw else ""
        line_count = len(text.splitlines()) if text else 0
        kind_counts: dict[str, int] = {}
        symbols: set[str] = set()
        for node in _iter_nodes(nodes):
            k = node.kind.value
            kind_counts[k] = kind_counts.get(k, 0) + 1
            if node.name and node.kind not in CONTAINERS and node.kind != Kind.FILE:
                symbols.add(node.name)

        tokens = shape_tokens_from_nodes(
            norm,
            nodes,
            exts,
            is_test=is_test,
            text=text,
        )
        sig = FileSignals(
            path=norm,
            lang=lang_name,
            blob_id=blob_id,
            symbol_names=tuple(sorted(symbols)),
            node_kinds=dict(sorted(kind_counts.items())),
            in_repo_edges=tuple(sorted(edges)),
            externals=tuple(sorted(exts)),
            shape_tokens=tokens,
            is_test=is_test,
            line_count=line_count,
        )
        with self._lock:
            self._file_cache.setdefault(norm, sig)
            return self._file_cache[norm]

    def _signals_for_item(self, item: Any) -> list[FileSignals]:
        return [self.file_signals(p) for p in _item_paths(item)]

    def to_text(self, item: Any) -> str:
        """render deterministic compact text representation of an item's rco signals."""
        sigs = self._signals_for_item(item)
        paths = [s.path for s in sigs]
        langs = sorted({s.lang for s in sigs if s.lang})
        symbols = sorted({sym for s in sigs for sym in s.symbol_names})[: self._max_symbols]
        edges = sorted({e for s in sigs for e in s.in_repo_edges})[: self._max_edges]
        externals = sorted({e for s in sigs for e in s.externals})[: self._max_edges]
        tokens = sorted({t for s in sigs for t in s.shape_tokens})[: self._max_tokens]

        lines: list[str] = []
        item_id = getattr(item, "id", "")
        if item_id:
            lines.append(f"id={item_id}")
        if paths:
            lines.append("paths=" + ",".join(paths))
        if langs:
            lines.append("langs=" + ",".join(langs))
        if symbols:
            lines.append("symbols=" + ",".join(symbols))
        if edges:
            lines.append("edges=" + ",".join(edges))
        if externals:
            lines.append("externals=" + ",".join(externals))
        if tokens:
            lines.append("shape=" + ",".join(tokens))
        rendered = "\n".join(lines)
        base_text = getattr(item, "text", "")
        if isinstance(base_text, str) and base_text.strip():
            base = base_text.strip()
            # idempotent: text that already starts with this item's rendered signal
            # block (an earlier adapt_items pass, or a row pre-rendered by to_text
            # for hc cli training) is returned unchanged instead of being prefixed
            # with the signal block a second time.
            if rendered and (base == rendered or base.startswith(rendered + "\n")):
                return base
            if rendered:
                return rendered + "\n" + base
            return base
        return rendered

    def extract_signals(self, items: Sequence[Any]) -> list[dict[str, float]]:
        """extract deterministic numeric signal dictionaries for a batch of items."""
        out: list[dict[str, float]] = []
        for item in items:
            sigs = self._signals_for_item(item)
            symbols = {sym for s in sigs for sym in s.symbol_names}
            edges = {e for s in sigs for e in s.in_repo_edges}
            externals = {e for s in sigs for e in s.externals}
            tokens = {t for s in sigs for t in s.shape_tokens}
            kind_totals: dict[str, int] = {}
            for s in sigs:
                for k, v in s.node_kinds.items():
                    kind_totals[k] = kind_totals.get(k, 0) + v
            out.append(
                {
                    "file_count": float(len(sigs)),
                    "line_count": float(sum(s.line_count for s in sigs)),
                    "symbol_count": float(len(symbols)),
                    "edge_count": float(len(edges)),
                    "external_count": float(len(externals)),
                    "shape_token_count": float(len(tokens)),
                    "test_file_count": float(sum(1 for s in sigs if s.is_test)),
                    "class_count": float(kind_totals.get(Kind.CLASS.value, 0)),
                    "func_count": float(
                        kind_totals.get(Kind.FUNCTION.value, 0)
                        + kind_totals.get(Kind.PROCEDURE.value, 0)
                    ),
                    "method_count": float(kind_totals.get(Kind.METHOD.value, 0)),
                    "route_count": float(kind_totals.get(Kind.ROUTE.value, 0)),
                    "table_count": float(
                        kind_totals.get(Kind.TABLE.value, 0)
                        + kind_totals.get(Kind.VIEW.value, 0)
                    ),
                    "command_count": float(kind_totals.get(Kind.COMMAND.value, 0)),
                }
            )
        return out

    def adapt_items(self, items: Sequence[Any]) -> list[Any]:
        """return adapted items with rco signal text and enriched metadata."""
        adapted: list[Any] = []
        for item in items:
            sigs = self._signals_for_item(item)
            rendered = self.to_text(item)
            orig_meta = dict(getattr(item, "metadata", {}) or {})
            orig_meta.update(
                {
                    "adapter_id": self.adapter_id,
                    "paths": [s.path for s in sigs],
                    "langs": sorted({s.lang for s in sigs if s.lang}),
                    "shape_tokens": sorted({t for s in sigs for t in s.shape_tokens}),
                }
            )
            if isinstance(item, ConceptItem):
                adapted.append(replace(item, text=rendered, metadata=orig_meta))
            else:
                item_cls = type(item)
                try:
                    adapted.append(item_cls(id=item.id, text=rendered, metadata=orig_meta))
                except TypeError:
                    adapted.append(
                        ConceptItem(
                            id=str(getattr(item, "id", "item")),
                            kind="file",
                            paths=tuple(s.path for s in sigs) or (str(getattr(item, "id", "item")),),
                            text=rendered,
                            metadata=orig_meta,
                        )
                    )
        return adapted
