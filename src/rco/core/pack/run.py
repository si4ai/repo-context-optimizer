"""`rco map` entry: builds the pack, measures its tokens, and reports it (split from core/pack.py, card 1619)."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from collections.abc import Callable
from typing import Sequence

from rco.core import build, forest, gitread, imports, memo, modules, textio
from rco.core.forest_model import (
    BuiltFrom,
    CallSite,
    FilePart,
    Pack,
    estimate_tokens,
    is_stale,
    pack_to_obj,
)
from rco.core.model import Node, Tree
from rco.core.output import Exit
from rco.prose import derived_prose
from rco.prose.derive import call_index, with_derived_docs
from rco.store import Store

from rco.core.pack.import_rank import _hop_key, rank_imports
from rco.core.pack.stored_edges import _code_sources, _map_from_store, live_sha, stored_edges
from rco.core.pack.parts import _call_sites, _parts
from rco.core.pack.import_slice import expand_barrels, names_in, slice_imported
from rco.core.pack.render import NOOP_NOTE, NOOP_NOTES, map_json, pack_markdown


def _built(repo: Path, sha: str, source: str, owners: Sequence[str] | None) -> BuiltFrom:
    """How fresh a pack at sha is. With --for, only paths in the owning modules count."""
    head = gitread.resolve(repo, "HEAD") if gitread.has_commit(repo) else None
    behind = gitread.commits_behind(repo, sha, head) if head else None
    differs = gitread.worktree_differs(repo, sha)
    if owners is not None:
        layout = modules.layout_at(repo, sha)
        keep = set(owners)
        differs = tuple(d for d in differs if layout.module_of(modules.for_path(d)) in keep)
    return BuiltFrom(source, head, behind, differs)


# a number no map holds, in the place of `used`: the JSON is built once and the digits swapped in
_USED_MARK = 987654321098765


def _measure(p: Pack) -> Pack:
    """p with `used` = estimated tokens of its own JSON (card 1388: measured from the
    JSON the command emits, not from markdown). `used` is part of that JSON, so repeat
    until the digit length settles."""
    text = textio.decode_outside(map_json(replace(p, used=_USED_MARK)))
    head, mark, tail = text.partition(str(_USED_MARK))
    if not mark or str(_USED_MARK) in tail:  # `used` is the only number that can look like this
        text = None
    used = 0
    for _ in range(4):
        body = head + str(used) + tail if text is not None else textio.decode_outside(map_json(replace(p, used=used)))
        nxt = estimate_tokens(body)
        if nxt == used:
            break
        used = nxt
    return replace(p, used=used)


def live_pack(repo: Path, sha: str, for_paths: list[str] | None, store: Store | None,
              on_live: Callable[[Path, str, list[str] | None], None]) -> Pack:
    """pack() for one CLI run: on_live(repo, snapshot sha, for_paths) runs first, and the working tree is read once."""
    with memo.scope():
        on_live(repo, live_sha(repo, sha), for_paths)
        return pack(repo, sha, for_paths, store)


def pack(repo: Path, sha: str, for_paths: Sequence[str] | None = None,
         store: Store | None = None, fit_to_imports: bool = True, as_if_head: bool = False,
         base: str | None = None) -> Pack:
    """Use the store when it has sha indexed; else build from git, writing nothing.

    fit_to_imports (card 1341; the CLI always sets it): with --for, print the
    one-line skip map when the --for files import nothing in the repo and
    have no call sites. Tests turn it off to see the full map on small fixtures.

    When sha is the current HEAD and the working tree differs, the map is
    built from a worktree snapshot so mid-change edits are in the outline;
    the header says `working tree included` and is not a staleness warning.
    Older SHAs and replay stay at the named commit.

    as_if_head (card 1344; rco replay): report freshness as if sha were HEAD
    with a clean working tree, which is what an agent mapping at that commit
    sees.

    base (card 1360): with --for, a Call sites section lists the first use,
    in each file that imports a --for file, of every public name of that
    --for file whose contract differs between base and the map's SHA.
    When base is None it is HEAD for a working-tree map (the edits so far)
    and nothing otherwise.
    """
    if not memo.active():
        with memo.scope():
            return pack(repo, sha, for_paths, store, fit_to_imports, as_if_head, base)
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return pack(repo, sha, for_paths, store, fit_to_imports, as_if_head, base)
    facts = facts_active()
    if facts is not None and not facts.in_batch():
        with facts.batch():
            return pack(repo, sha, for_paths, store, fit_to_imports, as_if_head, base)
    requested = sha
    sha = live_sha(repo, sha, as_if_head)
    live = sha != requested
    # The snapshot SHA is never in the store, so the map is built from git
    # and includes mid-change edits. Keep the store so prose for unchanged
    # modules is still attached (an uncommitted rco.toml must not drop it).
    m = _map_from_store(store, sha) if store is not None else None
    notes: list[str] = []
    source = "store"
    if m is None:
        m = build.build_map(repo, sha)
        notes.append("built from git (no published SHA in the store)")
        source = "git"
    sources = forest.read_sources(repo, sha)
    edges = stored_edges(store, m, sources) if source == "store" else None
    if edges is None:
        edges = imports.module_edges(forest.map_modules(m), sources)
    f = forest.compute_forest(m, edges, sources)
    entries = list(f.entries)
    if store is not None:
        entries = [replace(e, prose=store.get_prose(e.id)) for e in entries]
    trees_by = {t.module: t for t in m.trees}
    entries = [e if e.prose is not None and e.prose.text.strip()
               else replace(e, prose=derived_prose(trees_by[e.id], e.tree_hash))
               if e.id in trees_by else e for e in entries]
    entries = [replace(e, prose=None) if e.prose is not None and not e.prose.text.strip() else e
               for e in entries]
    by_id = {e.id: e for e in entries}
    if store is not None:
        from rco.prose import flags as prose_flags
        for e in entries:
            t = trees_by.get(e.id)
            bad = prose_flags(e.prose, t) if t is not None else ()
            if bad:
                notes.append(f"name-in-tree: {e.id}: {', '.join(bad)}")

    owners: list[str] = []
    if for_paths:
        layout = modules.layout_at(repo, sha)
        owners = sorted({layout.module_of(modules.for_path(p)) for p in for_paths} & set(by_id))
        if not owners:
            notes.append("no module owns the --for paths")
    hop_ids = sorted({n for o in owners for n in by_id[o].depends_on + by_id[o].used_by}
                     - set(owners), key=_hop_key)
    if as_if_head:
        built = BuiltFrom(source, requested, 0, ())
    elif live:
        # include the working tree, but report freshness against HEAD
        differs = gitread.worktree_differs(repo, requested)
        if for_paths:
            layout = modules.layout_at(repo, sha)
            keep = set(owners)
            differs = tuple(d for d in differs if layout.module_of(modules.for_path(d)) in keep)
        head = gitread.resolve(repo, "HEAD") if gitread.has_commit(repo) else None
        built = BuiltFrom("worktree", head, 0, differs)
    else:
        built = _built(repo, sha, source, owners if for_paths else None)
    trees: list[Tree] = []
    calls: list[CallSite] = []
    parts: list[FilePart] = []
    if base is None and live:
        base = requested
    if for_paths:
        code = _code_sources(repo, sha)
        fps = sorted({modules.for_path(p) for p in for_paths})
        paths = [e.path for e in gitread.ls_tree(repo, sha)]
        # card 1349: drop imported paths that are not code files (a JS/TS
        # import of package.json used to KeyError on the code-only dict)
        # card 1350: file_graph needs manifests (go.mod, Cargo.toml, package.json)
        # in sources so module-path and workspace imports resolve; 1349 still
        # drops non-code paths from the outline list
        ranked = [p for p in rank_imports(fps, imports.file_graph(paths, sources, local=True, only=fps))
                  if p in code]
        used_names = names_in(code, fps) if ranked else set()
        if ranked:
            ranked, used_names = expand_barrels(fps, ranked, paths, sources, code, m.trees, used_names)
        if base is not None and owners:
            calls = _call_sites(repo, base, fps, paths, sources)
        parts = _parts(repo, base, fps, m, code)
        if fit_to_imports and owners and not ranked and not calls:
            # card 1341: nothing in the repo to outline; the map is the note and
            # the --for files' own parts (card 1390)
            return _noop_pack(sha, (*notes, NOOP_NOTE), built, parts)
        rank = {p: i for i, p in enumerate(ranked)}
        per_file: dict[str, list[tuple[Tree, Node]]] = {}
        for t in m.trees:
            for n in t.nodes:
                if n.path in rank:
                    per_file.setdefault(n.path, []).append((t, n))
        # one Tree per imported file, nearest first
        for p in sorted(per_file, key=rank.__getitem__):
            t0 = per_file[p][0][0]
            trees.append(Tree(t0.module, t0.module_hash, t0.extractors,
                              tuple(n for _, n in per_file[p])))
        if trees:
            idx = call_index(m.trees, code, focus=trees)
            trees = [with_derived_docs(t, idx) for t in trees]
        # outline only the imported symbols the --for files name (both formats)
        trees = slice_imported(trees, used_names)
        # the --for Forest is the owning modules and the modules of the
        # imported files, not every one-hop module of the owner (a hub owner such
        # as a package root pulled in most of the repo)
        if owners:
            near = set(owners) | {layout.module_of(n.path) for t in trees for n in t.nodes if n.path}
            entries = [e for e in entries if e.id in near]
    if not owners:
        # card 1388: without --for (or when no module owns the --for paths), the
        # map holds every Tree at sha as stored (select, then JSON), the same
        # Trees `rco tree` prints
        trees = list(m.trees)
    if owners:
        # card 1342: with --for, the Forest is the owners and their one-hop
        # modules; the whole-repo Forest stays on the path without --for
        keep = set(owners) | set(hop_ids)
        entries = [e for e in entries if e.id in keep]
    stale = tuple(sorted(e.id for e in entries if is_stale(e.prose, e.tree_hash)))
    return _measure(Pack(sha, 0, tuple(entries), tuple(trees), stale, tuple(sorted(notes)),
                         built, tuple(calls), tuple(parts)))


def _noop_pack(sha: str, notes: Sequence[str], built: BuiltFrom | None,
               parts: Sequence[FilePart] = ()) -> Pack:
    """The short map for --for files with nothing else worth outlining (exit 0)."""
    return _measure(Pack(sha, 0, (), (), (), tuple(sorted(notes)), built, (), tuple(parts)))


def empty_pack() -> Pack:
    """A map for a git repo that has no commits yet (empty Forest, exit 0)."""
    return _measure(Pack("HEAD", 0, (), (), ()))


@dataclass(frozen=True)
class PackReport:
    pack: Pack
    for_label: str = ""

    def to_obj(self) -> dict:
        return pack_to_obj(self.pack)

    def to_markdown(self) -> str:
        return pack_markdown(self.pack, self.for_label)

    def exit_code(self) -> Exit:
        return Exit.FINDINGS if self.pack.stale else Exit.OK


def event_fields(p: Pack) -> dict:
    """Map token fields for the events line (card 1351); no budget (card 1388)."""
    return {
        "map_tokens": int(p.used),
        "map_skipped": any(n in p.notes for n in NOOP_NOTES),
    }
