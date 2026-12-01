"""Build Trees and Maps from a commit (tree-contract section 6)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Sequence

from rco import extract
from rco.core import canon, gitread, modules, redact
from rco.core.model import Kind, Map, Module, Node, SourceFile, Tree, node_sort_key
from rco.core.module_name import module_name


def _sorted(n: Node) -> Node:
    return replace(
        n,
        attrs=tuple(sorted(n.attrs)),
        children=tuple(sorted((_sorted(c) for c in n.children), key=node_sort_key)),
    )


def file_node(path: str, attrs: tuple[tuple[str, str], ...] = ()) -> Node:
    return Node(Kind.FILE, PurePosixPath(path).name, path, attrs=attrs,
                module=module_name(path))


def nodes_for(src: SourceFile, link: bool = False) -> list[Node]:
    """Every extractor that claims the file; FILE outline when none does."""
    if link:
        return [file_node(src.path, (("link", "1"),))]
    if src.data.startswith(gitread.LFS_MAGIC):
        return [file_node(src.path, (("lfs", "pointer"),))]
    out: list[Node] = []
    claimed = False
    for ex in extract.EXTRACTORS:
        if ex.claims(src.path):
            claimed = True
            out.extend(ex.extract(src))
    if not claimed:
        return [file_node(src.path)]
    # duplicate FILE error nodes from several extractors collapse into one
    seen: set[tuple] = set()
    uniq = []
    for n in out:
        if n.kind is Kind.FILE:
            k = (n.name, n.path, n.attrs)
            if k in seen:
                continue
            seen.add(k)
        uniq.append(n)
    return uniq


def _extract_job(arg: tuple[str, str, bytes, bool]) -> tuple[str, str, bool, tuple[Node, ...]]:
    """
    Pure worker: path, blob, bytes, link -> nodes. No store and no memo.
    """
    path, blob, data, link = arg
    return path, blob, link, _compute_file_nodes(SourceFile(path, blob, data), link)


def _extract_job_pooled(arg: tuple[str, str, bytes, bool]
                        ) -> tuple[str, str, bool, tuple[Node, ...], tuple[tuple[str, object], ...]]:
    """
    _extract_job in a worker process, plus the source scans it made (card 1437).

    The main process keeps them in its memo, so the edge rules that read the
    same text later (file_edges) do not scan it again. Each scan goes back as
    (lang, Scan); its key text is Scan.text, so the text is not sent twice.
    """
    from rco.core import memo
    with memo.scope():
        path, blob, link, nodes = _extract_job(arg)
        scans = tuple((key[1], value) for key, value in memo.entries("scan"))
    return path, blob, link, nodes, scans


def _nodes_key(src: SourceFile, link: bool) -> tuple[str, object, bool]:
    """The memo key of a file's nodes: its blob id, or its bytes when it has no blob."""
    return (src.path, src.blob or src.data, link)


def read_sources(repo: Path, ents: Sequence[gitread.Entry],
                 links: frozenset[str]) -> dict[str, SourceFile]:
    """path -> SourceFile for ents, reading from git only the blobs whose nodes are not known.

    Inside a memo.scope(), a file whose nodes this run already holds, or the facts store
    holds for its blob, path, extractor versions and link flag (card 1373), is not read:
    its nodes go into the memo and its SourceFile has empty data. Use the result only to
    build Trees (build_tree, fill_file_nodes). Outside a scope every blob is read (card 1574).
    """
    from rco.core import memo
    from rco.store.facts import active as facts_active
    store = facts_active() if memo.active() else None
    vers = extract.versions()
    known: set[str] = set()
    for e in ents:
        if e.path in links or not memo.active():
            continue
        src = SourceFile(e.path, e.blob, b"")
        if memo.has("file_nodes", _nodes_key(src, False)):
            known.add(e.path)
        elif store is not None and e.blob:
            hit = store.get(e.blob, e.path, vers, False)
            if hit is not None:
                memo.store("file_nodes", _nodes_key(src, False), hit)
                known.add(e.path)
    from rco.core.reader import GitSource
    data = GitSource(repo).read([e.blob for e in ents
                                 if e.path not in links and e.path not in known])
    return {e.path: SourceFile(e.path, e.blob,
                               b"" if e.path in links or e.path in known else data[e.blob])
            for e in ents}


def _compute_file_nodes(src: SourceFile, link: bool) -> tuple[Node, ...]:
    return tuple(_sorted(redact.redact_node(n)) for n in nodes_for(src, link))


def _file_nodes(src: SourceFile, link: bool) -> tuple[Node, ...]:
    """The redacted, sorted nodes of one file.

    A memo.scope() caches them by path and bytes for the rest of the run.
    A facts store (card 1373) caches them on disk by blob sha, path,
    extractor versions and the symlink flag, and is filled only with
    nodes this run actually computed.
    """
    from rco import extract
    from rco.core import memo
    from rco.store import StoreConflict
    from rco.store.facts import active as facts_active

    def load_or_compute() -> tuple[Node, ...]:
        store = facts_active()
        vers = extract.versions()
        if store is not None and src.blob:
            hit = store.get(src.blob, src.path, vers, link)
            if hit is not None:
                return hit
        value = _compute_file_nodes(src, link)
        if store is not None and src.blob:
            try:
                store.put(src.blob, src.path, vers, link, value)
            except StoreConflict:
                hit = store.get(src.blob, src.path, vers, link)
                if hit is not None:
                    return hit
                raise
        return value

    return memo.cached("file_nodes", _nodes_key(src, link), load_or_compute)


def keep_file_nodes(path: str, blob: str, link: bool, nodes: tuple[Node, ...]) -> None:
    """Keep nodes computed elsewhere (OutlineReader) as _file_nodes would: in this run's memo
    and in the facts store's file-node rows."""
    from rco.core import memo
    from rco.store import StoreConflict
    from rco.store.facts import active as facts_active
    if memo.active():
        memo.store("file_nodes", (path, blob, link), nodes)
    store = facts_active()
    if store is not None and blob:
        try:
            store.put(blob, path, extract.versions(), link, nodes)
        except StoreConflict:
            pass


def nodes_of_blob(repo: Path, path: str, blob: str, sources=None) -> tuple[Node, ...]:
    """The nodes of one non-link file by blob id, through OutlineReader: from this run or the
    facts store when held, else read through the reader (or from sources, a Sources of the
    same commit) and computed (cards 1582, 1594)."""
    from rco.core.outline import OutlineReader
    from rco.core.reader import BaseReader, GitSource
    reader = sources.reader if sources is not None else BaseReader(GitSource(repo))
    return reader.like(OutlineReader).nodes(repo, path, blob, sources, False)


def build_tree(module: Module, files: Sequence[SourceFile],
               links: frozenset[str] = frozenset()) -> Tree:
    """Tree of one module. files must cover module.files; links are symlink paths."""
    by_path = {f.path: f for f in files}
    nodes: list[Node] = []
    for p in module.files:
        nodes.extend(_file_nodes(by_path[p], p in links))
    vers = extract.versions()
    return Tree(
        module=module.id,
        module_hash=canon.module_hash(module, {f.path: f.blob for f in files}, vers),
        extractors=vers,
        nodes=tuple(sorted(nodes, key=node_sort_key)),
    )


def build_map(repo: Path, sha: str, only: Sequence[str] | None = None) -> Map:
    """Map of every module at sha, or of the modules that own the paths in only."""
    from rco.core import memo
    from rco.store.facts import active as facts_active, scope as facts_scope
    if not memo.active():
        with memo.scope():
            return build_map(repo, sha, only)
    if facts_active() is None:
        with facts_scope():
            return build_map(repo, sha, only)
    notes: list[str] = []
    entries: list[gitread.Entry] = []
    for e in gitread.ls_tree(repo, sha):
        if e.mode == gitread.MODE_SUBMODULE:
            notes.append(f"skipped submodule {e.path}")
        else:
            entries.append(e)
    layout = modules.layout_at(repo, sha, entries)
    notes.extend(layout.notes)
    mods = layout.group(e.path for e in entries)
    if only is not None:
        want = {layout.module_of(modules.for_path(p)) for p in only}
        mods = tuple(m for m in mods if m.id in want)
    keep = {p for m in mods for p in m.files}
    entries = [e for e in entries if e.path in keep]
    links = frozenset(e.path for e in entries if e.mode == gitread.MODE_SYMLINK)
    srcs = read_sources(repo, entries, links)
    fill_file_nodes(srcs, links)
    trees = tuple(build_tree(m, [srcs[p] for p in m.files], links) for m in mods)
    return Map(sha=sha, trees=trees, notes=tuple(sorted(notes)))


def fill_file_nodes(srcs: dict[str, SourceFile], links: frozenset[str]) -> None:
    """Load or compute every file's nodes; leftover misses run in the pool."""
    from rco import extract
    from rco.core import coord, memo
    from rco.store import StoreConflict
    from rco.store.facts import active as facts_active

    store = facts_active()
    vers = extract.versions()
    jobs: list[tuple[str, str, bytes, bool]] = []
    for path in sorted(srcs):
        src = srcs[path]
        link = path in links
        if memo.has("file_nodes", _nodes_key(src, link)):
            continue
        if store is not None and src.blob:
            hit = store.get(src.blob, src.path, vers, link)
            if hit is not None:
                memo.store("file_nodes", _nodes_key(src, link), hit)
                continue
        jobs.append((src.path, src.blob, src.data, link))
    workers = coord.worker_count(len(jobs))
    if workers > 0 and memo.active():
        pooled = coord.run_jobs(_extract_job_pooled, jobs, workers)
        for *_, scans in pooled:
            for lang, scan in scans:
                memo.store("scan", (scan.text, lang), scan)
        results = [r[:4] for r in pooled]
    else:
        results = coord.run_jobs(_extract_job, jobs, workers)
    from contextlib import nullcontext
    writer = store.batch() if store is not None else nullcontext()
    with writer:
        for path, blob, link, nodes in results:
            src = srcs[path]
            memo.store("file_nodes", _nodes_key(src, link), nodes)
            if store is not None and blob:
                try:
                    store.put(blob, path, vers, link, nodes)
                except StoreConflict:
                    hit = store.get(blob, path, vers, link)
                    if hit is not None:
                        memo.store("file_nodes", _nodes_key(src, link), hit)
