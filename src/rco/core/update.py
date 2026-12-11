"""`rco map --preload`: publish a SHA to the store (Phase 2 step 3; card 1403).

Order (README sequence diagram, verify/spin/rco_update.pml variant fixed):

1. Hash every module of NEW from git blob ids (no parsing). Modules the
   diff from the published pointer touched go first, then the rest.
2. Extract and store the Tree of every module whose ModuleHash is not in the
   store yet (rule 2: complete SHAs only, not only the diff).
3. Write the sha index of NEW.
4. Move the pointer with one compare-and-swap, and only when NEW descends
   from the pointer it replaces (rule 1). A pointer that moved meanwhile is
   re-read; one that moved past NEW refuses the swap, and nothing more is
   written (late finisher).
5. Only once the pointer shows NEW, queue a prose rewrite for each module of
   NEW that has no prose for its TreeHash and is not queued yet (rule 4).
   The queue is derived from that staleness, not from what this run changed,
   so a run killed after the swap and before the queue is repaired by the
   next run, even one that finds NEW already published.

Staleness is never written (rule 3). No holds, no locks. Running the same
update twice equals running it once (content-addressed writes).
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from rco import extract
from rco.core import build, canon, gitread, modules, textio
from rco.core.forest_model import DEFAULT_POINTER, SCHEMA_UPDATE, UpdateResult
from rco.core.model import Module, SourceFile
from rco.core.output import Exit
from rco.store import IndexRow, NodeKind, Store

SCHEMA_CLEAR = "rco.map-clear/1"

# Test-only crash hook: called as hook(point, detail) at each crash point.
# Points: "extract" (before a module's Tree is written), "index" (before the
# sha index), "swap" (before the pointer CAS), "queue" (before queueing).
Hook = Callable[[str, str], None]


def is_ancestor(repo: Path, old: str, new: str) -> bool:
    """git merge-base --is-ancestor OLD NEW (a SHA is its own ancestor)."""
    p = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new],
                       capture_output=True)
    if p.returncode not in (0, 1):
        return False  # unknown OLD (e.g. history rewritten): never treat NEW as descending
    return p.returncode == 0


def _changed_paths(repo: Path, old: str, new: str) -> set[str]:
    out = gitread._git(repo, "diff", "--name-only", "-z", "--no-renames", old, new)
    return {textio.decode_outside(p) for p in out.split(b"\0") if p}


@dataclass(frozen=True)
class _Plan:
    mods: tuple[Module, ...]
    hashes: dict[str, str]  # module id -> ModuleHash
    entries: dict[str, gitread.Entry]
    layout: modules.Layout


def _plan(repo: Path, sha: str) -> _Plan:
    entries = {e.path: e for e in gitread.ls_tree(repo, sha) if e.mode != gitread.MODE_SUBMODULE}
    layout = modules.layout_at(repo, sha, tuple(entries.values()))
    mods = layout.group(entries)
    vers = extract.versions()
    hashes = {m.id: canon.module_hash(m, {p: entries[p].blob for p in m.files}, vers)
              for m in mods}
    return _Plan(mods, hashes, entries, layout)


def _extract(repo: Path, plan: _Plan, mod: Module):
    ents = [plan.entries[p] for p in mod.files]
    links = frozenset(e.path for e in ents if e.mode == gitread.MODE_SYMLINK)
    data = gitread.read_blobs(repo, [e.blob for e in ents if e.path not in links])
    srcs = [SourceFile(e.path, e.blob, b"" if e.path in links else data[e.blob]) for e in ents]
    return build.build_tree(mod, srcs, links)


def _complete(store: Store, sha: str) -> bool:
    """sha is indexed and every Tree its index names is stored."""
    rows = store.list_by_sha(sha)
    return bool(rows) and all(store.get_node(NodeKind.TREE, r.module_hash) is not None
                              for r in rows)


def _prefetch(repo: Path, plan: _Plan, mods: list[Module]) -> None:
    """Load or compute the nodes of every file of mods in one pass: one blob read, the
    facts store (card 1373) and the worker pool, so the per-module extracts that follow
    only build Trees from the kept nodes."""
    ents = [plan.entries[p] for m in mods for p in m.files]
    links = frozenset(e.path for e in ents if e.mode == gitread.MODE_SYMLINK)
    data = gitread.read_blobs(repo, [e.blob for e in ents if e.path not in links])
    srcs = {e.path: SourceFile(e.path, e.blob, b"" if e.path in links else data[e.blob])
            for e in ents}
    build.fill_file_nodes(srcs, links)


def _store_trees(repo: Path, store: Store, plan: _Plan, order, hit: Hook,
                 extracted: list[str]) -> dict[str, str]:
    """Extract and store every Tree of plan the store lacks; module id -> TreeHash."""
    from rco.core import memo
    from rco.store.facts import active as facts_active, scope as facts_scope
    if not memo.active():
        with memo.scope():
            return _store_trees(repo, store, plan, order, hit, extracted)
    if facts_active() is None:
        with facts_scope():
            return _store_trees(repo, store, plan, order, hit, extracted)
    missing = [m for m in order if store.get_node(NodeKind.TREE, plan.hashes[m.id]) is None]
    if missing:
        _prefetch(repo, plan, missing)
    trees: dict[str, str] = {}
    for mod in order:
        mh = plan.hashes[mod.id]
        have = store.get_node(NodeKind.TREE, mh)
        if have is None:
            hit("extract", mod.id)
            t = _extract(repo, plan, mod)
            assert t.module_hash == mh, f"module hash drift for {mod.id}"
            store.put_node(NodeKind.TREE, mh, canon.tree_to_obj(t))
            if mod.id not in extracted:
                extracted.append(mod.id)
            trees[mod.id] = canon.tree_hash(t)
        else:
            trees[mod.id] = canon.tree_hash(canon.tree_from_obj(have))
    return trees


def _rows(plan: _Plan, trees: dict[str, str]) -> tuple[IndexRow, ...]:
    return tuple(IndexRow(m.id, plan.hashes[m.id], trees[m.id]) for m in plan.mods)


# a concurrent `rco map --clear` can empty the store between the Trees and the
# index or the CAS; each retry re-extracts. More clears than this in one run fail.
_TRIES = 5


def fill(repo: Path, store: Store, sha: str) -> tuple[str, ...]:
    """Lazy fill for a plain `rco map` read (card 1403, SPIN P11): store the Trees of
    sha the store lacks, then its index. Never moves a pointer (P10). When a clear
    removed a Tree meanwhile, the index is skipped (P12); the next read refills."""
    sha = gitread.resolve(repo, sha)
    if store.list_by_sha(sha):
        return ()  # indexed means complete: index writes check Trees, a clear drops both (P12)
    plan = _plan(repo, sha)
    extracted: list[str] = []
    trees = _store_trees(repo, store, plan, sorted(plan.mods, key=lambda m: m.id),
                         lambda point, detail: None, extracted)
    store.index_sha(sha, _rows(plan, trees), require_trees=True)
    return tuple(extracted)


def update(repo: Path, store: Store, new: str, name: str = DEFAULT_POINTER,
           hook: Hook | None = None) -> UpdateResult:
    hit = hook or (lambda point, detail: None)
    new = gitread.resolve(repo, new)
    start = store.get_pointer(name)
    notes: list[str] = []
    if start == new:
        if _complete(store, new):
            return UpdateResult(name, start, new, False, (), _queue_missing(store, new, hit),
                                ("already published",))
        notes.append("already published, but Trees were missing: rebuilt them")
    elif start is not None and not is_ancestor(repo, start, new):
        return UpdateResult(name, start, new, False, (), (),
                            (f"refused: {new[:12]} does not descend from {name}={start[:12]}",))

    plan = _plan(repo, new)
    touched: set[str] = set()
    if start is not None and start != new:
        touched = {plan.layout.module_of(p) for p in _changed_paths(repo, start, new)}
    order = sorted(plan.mods, key=lambda m: (m.id not in touched, m.id))

    # rule 2: every module of NEW is in the store before anything points at it.
    # The index write checks that in its own transaction (card 1403, TXCHECK).
    extracted: list[str] = []
    for _ in range(_TRIES):
        trees = _store_trees(repo, store, plan, order, hit, extracted)
        hit("index", new)
        if store.index_sha(new, _rows(plan, trees), require_trees=True):
            break
    else:
        raise RuntimeError(f"store kept losing Trees of {new[:12]} (concurrent clears)")

    # rule 1: one CAS from the pointer we replace, only forward; the CAS also
    # checks NEW's index and Trees are stored, in the same transaction
    hit("swap", new)
    cur = store.get_pointer(name)
    lost = 0
    while True:
        if cur == new:
            notes.append("already published by another update")
            return UpdateResult(name, start, new, False, tuple(extracted),
                                _queue_missing(store, new, hit), tuple(notes))
        if cur is not None and not is_ancestor(repo, cur, new):
            notes.append(f"refused: {name} moved past {new[:12]} to {cur[:12]}")
            return UpdateResult(name, start, new, False, tuple(extracted), (), tuple(notes))
        if store.set_pointer(name, cur, new, require_trees=True):
            break
        now = store.get_pointer(name)
        if now == cur:  # refused with the pointer unchanged: a clear took NEW's Trees or index
            lost += 1
            if lost > _TRIES:
                raise RuntimeError(f"store kept losing Trees of {new[:12]} (concurrent clears)")
            trees = _store_trees(repo, store, plan, order, hit, extracted)
            store.index_sha(new, _rows(plan, trees), require_trees=True)
        cur = now  # moved meanwhile: re-read and re-check

    # rule 4: prose rewrites only after the pointer write
    return UpdateResult(name, cur, new, True, tuple(extracted), _queue_missing(store, new, hit),
                        tuple(notes))


def _queue_missing(store: Store, sha: str,
                   hit: Callable[[str, str], None]) -> tuple[str, ...]:
    """Queue every module of the published sha with no prose for its TreeHash.

    Derived from staleness (rule 3), so it is idempotent and repairs a run
    killed between the swap and the queue. Rows already queued are left as
    they are; the result names only the modules queued by this call. Call
    only when the pointer already shows sha (rule 4).
    """
    waiting = set(store.queued())
    todo = [(r.module, r.tree_hash) for r in sorted(store.list_by_sha(sha))
            if (r.module, r.tree_hash) not in waiting
            and store.get_prose(r.module, r.tree_hash) is None]
    hit("queue", sha)
    for module, tree_hash in todo:
        store.enqueue(module, tree_hash)
    return tuple(m for m, _ in todo)


def result_to_obj(r: UpdateResult) -> dict:
    return {"schema": SCHEMA_UPDATE, "name": r.name, "old": r.old, "new": r.new,
            "swapped": r.swapped, "extracted": list(r.extracted), "queued": list(r.queued),
            "notes": list(r.notes)}


@dataclass(frozen=True)
class UpdateReport:
    result: UpdateResult

    def to_obj(self) -> dict:
        return result_to_obj(self.result)

    def to_markdown(self) -> str:
        r = self.result
        state = "published" if r.swapped else "not moved"
        lines = [f"# rco map --preload  ({r.name}: {(r.old or '-')[:12]} -> {r.new[:12]}, {state})", "",
                 f"- extracted: {len(r.extracted)} module(s)",
                 f"- queued for prose: {len(r.queued)} module(s)"]
        lines += [f"- note: {n}" for n in r.notes]
        return "\n".join(lines) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK  # a refused swap is not an error


@dataclass(frozen=True)
class ClearReport:
    """What `rco map --clear` did (card 1403)."""
    cleared: bool          # False: there was no store to clear
    name: str | None       # the one pointer removed, or None for every pointer

    def to_obj(self) -> dict:
        return {"schema": SCHEMA_CLEAR, "cleared": self.cleared, "name": self.name}

    def to_markdown(self) -> str:
        what = f"pointer {self.name}" if self.name else "every pointer"
        return (f"# rco map --clear  (store emptied: Trees, index, prose, {what})\n"
                if self.cleared else "# rco map --clear  (no store: nothing to clear)\n")

    def exit_code(self) -> Exit:
        return Exit.OK


def store_for_map(repo: Path, sha: str) -> Store | None:
    """The store `rco map` reads, lazily filled for sha (card 1403). Never created:
    None when the repo has none. A cache that cannot be written leaves the map
    as built, with a note on stderr."""
    import sqlite3

    from rco.core.config import open_store
    from rco.core.output import note
    from rco.store import StoreConflict
    store = open_store(repo, create=False)
    if store is not None:
        try:
            fill(repo, store, sha)
        except (StoreConflict, OSError, sqlite3.Error) as e:
            note(f"store not filled: {e}")
    return store


def _close(store: Store) -> None:
    """Release a store this command opened: Windows cannot delete a database file
    that is still open. A backend with no close() (a plug-in) is left as it is."""
    close = getattr(store, "close", None)
    if close is not None:
        close()


def store_format(fmt: str, given: bool, preload: bool) -> str:
    """Output format of `rco map --preload`/`--clear`: as asked, else a Markdown summary
    of counts for a preload (a cold one listed every module in JSON) and JSON for --clear."""
    if given:
        return fmt
    return "markdown" if preload else "json"


def map_store(repo: Path, sha: str, preload: bool, clear: bool, name: str | None,
              lookup: bool = False):
    """`rco map --clear` and/or `--preload` (card 1403): clear first, then publish
    sha (create the store, move the pointer, drain prose)."""
    from rco.core.config import open_store
    from rco.core.output import UsageError
    if not (preload or clear):
        raise UsageError("--name goes with --preload or --clear")
    if lookup:
        raise UsageError("--preload and --clear take no --for, --list, --search or --get")
    cleared = False
    if clear:
        store = open_store(repo, create=False)
        if store is not None:
            try:
                store.clear(name)
            finally:
                _close(store)
            cleared = True
        if not preload:
            return ClearReport(cleared, name)
    from rco.prose import drain_queue
    pointer = name or DEFAULT_POINTER
    store = open_store(repo, create=True)
    try:
        res = update(repo, store, sha, pointer)
        from rco.core.pack import preload_edges
        preload_edges(repo, store, res.new)  # what a later `rco map` would parse again
        drain_queue(repo, store, pointer)  # mined prose: queue is not a separate CLI step
    finally:
        _close(store)
    if cleared:
        res = replace(res, notes=("cleared first", *res.notes))
    return UpdateReport(res)

