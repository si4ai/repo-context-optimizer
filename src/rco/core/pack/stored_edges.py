"""stored maps and import edges of `rco map`, and the live snapshot sha (split from core/pack.py, card 1619)."""
from __future__ import annotations

from pathlib import Path

from rco.core import canon, forest, gitread, imports, memo
from rco.core.model import Map
from rco.registry import lang_of
from rco.store import NodeKind, Store


def _code_sources(repo: Path, sha: str):
    """Bytes of every registry-language file at sha, for the call index: a Sources, so a
    file is read only when the index or the parts ask for it (card 1582)."""
    from rco.core.sources import Sources
    ents = [e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
            and lang_of(e.path)]
    return Sources(repo, ents)


def _edges_key(m: Map) -> str:
    """The store key of a map's module edges: its modules' ids, files and
    ModuleHashes, and the edge rules' versions. The same commit gives the same key."""
    from rco.core.edges import edges_versions
    from rco.store.facts import layer_key
    return layer_key("module_edges", m.sha,
                     [[t.module, t.module_hash] for t in m.trees], list(edges_versions()))


def stored_edges(store: Store | None, m: Map, sources, fill: bool = True
                 ) -> dict[str, tuple[str, ...]] | None:
    """Module edges of a published map from the store (NodeKind.EDGES), computed and
    stored on a miss when fill. Edges cost most of a map built from the store, so
    `rco map --preload` stores them and a later `rco map` reads them (no git parse).
    None without a store; a store that cannot be written still returns the edges."""
    import sqlite3

    from rco.store import StoreConflict
    if store is None:
        return None
    key = _edges_key(m)
    hit = store.get_node(NodeKind.EDGES, key)
    if hit is not None:
        return {k: tuple(v) for k, v in hit["depends_on"].items()}
    if not fill:
        return None
    edges = imports.module_edges(forest.map_modules(m), sources)
    try:
        store.put_node(NodeKind.EDGES, key, {"depends_on": {k: list(v) for k, v in edges.items()}})
    except (StoreConflict, OSError, sqlite3.Error):
        pass
    return edges


def preload_edges(repo: Path, store: Store, sha: str) -> bool:
    """Store the module edges of a published sha (`rco map --preload`); False when
    sha is not fully in the store."""
    m = _map_from_store(store, sha)
    if m is None:
        return False
    if store.get_node(NodeKind.EDGES, _edges_key(m)) is None:  # stored: no source read (card 1574)
        stored_edges(store, m, forest.read_sources(repo, sha))
    return True


def _map_from_store(store: Store, sha: str) -> Map | None:
    rows = store.list_by_sha(sha)
    if not rows:
        return None
    trees = []
    for r in rows:
        obj = store.get_node(NodeKind.TREE, r.module_hash)
        if obj is None:
            return None  # incomplete in this store: build from git instead
        trees.append(canon.tree_from_obj(obj))
    return Map(sha, tuple(trees))


def live_sha(repo: Path, sha: str, as_if_head: bool = False) -> str:
    """The SHA pack should build from: a worktree snapshot when sha is HEAD and dirty.

    Older SHAs and replay (as_if_head) stay at the named commit, so the
    same commit still gives the same output. The snapshot is a git commit
    object (gitread.snapshot); same working tree, same SHA.
    """
    if as_if_head or not gitread.has_commit(repo):
        return sha
    return memo.cached("live_sha", (str(Path(repo).resolve()), sha), lambda: _live_sha(repo, sha))


def _live_sha(repo: Path, sha: str) -> str:
    head = gitread.resolve(repo, "HEAD")
    if sha != head or not gitread.worktree_differs(repo, sha):
        return sha
    return gitread.snapshot(repo, "worktree")
