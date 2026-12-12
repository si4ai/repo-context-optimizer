"""Import edges of one file in any language (Forest; README "depends-on and used-by").

Each language's rule (rco.lang.<language>.edges, picked through
rco.registry) reads one file's bytes at a SHA and returns the in-repo paths
it imports. Only edges that resolve to a file in the repo count; packages
from a registry, the standard library and anything computed at run time are
ignored. Comments and strings are masked first (rco.lang.engine), so a
commented-out import adds no edge. Each language's package docstring says
what its rule reads.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Mapping, Sequence

from rco.lang.facts import RepoFacts
from rco.registry import LANGUAGES, lang_of, pick

MANIFEST_NAMES = tuple(n for lang in LANGUAGES for n in lang.manifests)
MANIFEST_SUFFIXES = tuple(s for lang in LANGUAGES for s in lang.manifest_suffixes)


def is_manifest(path: str) -> bool:
    """A manifest the edge rules read: a named file, or one with a project suffix (.csproj)."""
    name = path.rsplit("/", 1)[-1]
    return name in MANIFEST_NAMES or name.endswith(MANIFEST_SUFFIXES)


def repo_facts(paths: frozenset[str], sources: Mapping[str, bytes]) -> RepoFacts:
    """Every path, plus what each language's index reads from manifests and sources."""
    fields: dict[str, object] = {}
    for lang in LANGUAGES:
        fields.update(lang.index(paths, sources))
    return RepoFacts(frozenset(paths), **fields)


def file_edges(path: str, data: bytes, f: RepoFacts, local: bool = False,
               digest: str | None = None) -> tuple[str, ...]:
    """In-repo paths a file imports, sorted, itself excluded; () for a file in no language.

    local also tries an unresolved import against the file's own directory,
    as a script or a test run from there sees it (languages that read it).
    """
    lang = lang_of(path)
    if not lang:
        return ()
    from rco.store.facts import active as facts_active, cached_layer, layer_key
    def compute() -> list[str]:
        return list(pick(lang).file_edges(path, data, f, local))
    store = facts_active()
    if store is None:
        return tuple(compute())
    import hashlib
    if digest is None:
        digest = facts_digest(f)
    key = layer_key("file_edges", path, hashlib.sha256(data).hexdigest(), int(local),
                    digest, list(edges_versions()))
    return tuple(cached_layer("file_edges", key, compute))


def _edges_chunk(job: tuple[RepoFacts, bool, list[tuple[str, bytes]]]) -> list[tuple[str, ...]]:
    """Worker body: the edges of each (path, bytes) in one chunk, in order. Pure, no store."""
    f, local, items = job
    return [tuple(pick(lang_of(p)).file_edges(p, data, f, local)) if lang_of(p) else ()
            for p, data in items]


def file_edges_many(items: Sequence[tuple[str, bytes]], f: RepoFacts, local: bool = False,
                    digest: str | None = None) -> dict[str, tuple[str, ...]]:
    """file_edges for every (path, bytes), computing the uncached ones on a worker pool.

    The result is the same as calling file_edges on each path: stored layers
    are read first, the leftovers are computed (in this process for a few,
    on RCO_WORKERS workers for many), and each is stored under the same key.
    """
    import hashlib
    from rco.core import coord
    from rco.store.facts import active as facts_active, cached_layer, layer_key
    store = facts_active()
    out: dict[str, tuple[str, ...]] = {}
    todo: list[tuple[str, bytes]] = []
    keys: dict[str, str] = {}
    if store is not None and digest is None:
        digest = facts_digest(f)
    for p, data in items:
        if not lang_of(p):
            out[p] = ()
            continue
        if store is None:
            todo.append((p, data))
            continue
        key = layer_key("file_edges", p, hashlib.sha256(data).hexdigest(), int(local),
                        digest, list(edges_versions()))
        hit = store.get_layer("file_edges", key)
        if hit is not None:
            import json
            out[p] = tuple(json.loads(bytes(hit)))
        else:
            keys[p] = key
            todo.append((p, data))
    # a worker has no memo: when this process already scanned most of these files
    # (a map build just did), computing here is cheaper than scanning them again
    from rco.core import memo
    scanned = memo.count("scan") >= len(todo) // 2
    workers = 0 if scanned else coord.worker_count(len(todo))
    if workers > 0:
        n = min(len(todo), workers * 4)
        jobs = [(f, local, todo[i::n]) for i in range(n)]
        parts = coord.run_jobs(_edges_chunk, jobs, workers, chunksize=1)
        for i, part in enumerate(parts):
            for (p, _), e in zip(todo[i::n], part):
                out[p] = e
    elif todo:
        for p, e in zip((p for p, _ in todo), _edges_chunk((f, local, todo))):
            out[p] = e
    if store is not None:
        for p, _ in todo:
            value = list(out[p])
            out[p] = tuple(cached_layer("file_edges", keys[p], lambda v=value: v))
    return {p: out[p] for p, _ in items}


def lazy_facts(paths, sources):
    """(facts(), digest()) for sources. facts() reads what the language indexes read, on the
    first call. For a Sources, the facts are kept by the blob ids of only the files the indexes
    read (card 1590), so a change to a file no index reads keeps them and reads nothing more."""
    from rco.core.sources import Sources, cached_by_reads, paths_key
    box: list[tuple[RepoFacts, frozenset[str]]] = []

    def facts() -> RepoFacts:
        if not box:
            if isinstance(sources, Sources):
                # kept by the blob ids of the files the indexes read (card 1590): a change to
                # any other file reads none of them again
                from rco.lang.facts import facts_from_json, facts_to_json
                read: set[str] = set()

                def compute():
                    with sources.tracking() as got:
                        obj = facts_to_json(repo_facts(frozenset(paths), sources))
                    read.update(got)
                    return obj, got
                obj = cached_by_reads("repo_facts", [paths_key(paths)], sources, compute,
                                      code=("rco.lang.facts",))
                box.append((facts_from_json(obj), frozenset(read)))
            else:
                box.append((repo_facts(frozenset(paths), sources), frozenset()))
        return box[0][0]

    def digest() -> str:
        return facts_digest(facts())  # facts() is kept by the files it read: no read on a hit

    return facts, digest


def file_edges_blobs(names: Sequence[str], sources, facts, digest, local: bool = False
                     ) -> dict[str, tuple[str, ...]]:
    """file_edges for each path of a Sources, kept by blob id, path, local flag and the repo
    facts digest (card 1582): a file with its edges stored is not read, and facts() (which
    reads manifests) is called only when some file is missing."""
    import json
    from rco.core.canon import canonical_json
    from rco.core.sources import SCHEMA
    from rco.store import StoreConflict
    from rco.store.facts import active as facts_active, layer_key
    store = facts_active()
    if store is None:
        sources.fetch(names)
        return file_edges_many([(p, sources[p]) for p in names], facts(), local)
    dg = digest()
    vers = [list(v) for v in edges_versions()]
    out: dict[str, tuple[str, ...]] = {}
    keys: dict[str, str] = {}
    missing: list[str] = []
    for p in names:
        if not lang_of(p):
            out[p] = ()
            continue
        keys[p] = layer_key("file_edges_blob", SCHEMA, p, sources.blob(p), int(local), dg, vers)
        hit = store.get_layer("file_edges_blob", keys[p])
        if hit is None:
            missing.append(p)
        else:
            out[p] = tuple(json.loads(bytes(hit)))
    if missing:
        sources.fetch(missing)
        got = file_edges_many([(p, sources[p]) for p in missing], facts(), local, digest=dg)
        for p in missing:
            out[p] = got[p]
            try:
                store.put_layer("file_edges_blob", keys[p], canonical_json(list(got[p])))
            except StoreConflict:
                pass
    return out


def edges_versions() -> tuple[tuple[str, str], ...]:
    """Sorted (name, version) of every extractor the edge rules sit beside."""
    from rco import extract
    return extract.versions()


def _jsonable(obj: object) -> object:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted((_jsonable(v) for v in obj), key=lambda x: repr(x))
    return obj


def facts_digest(f: RepoFacts) -> str:
    """A content hash of the repo-wide facts the edge rules read."""
    from rco.store.facts import layer_key
    return layer_key("repo_facts", _jsonable(asdict(f)))
