"""Computed Forest (Phase 2 step 2; docs/design/forest-contract.md, section 2).

Everything here is computed from git: layer, depends_on and used_by from
the import graph, entry points, and the commands, tables and routes each
module's Tree owns. No prose: that is step 4.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from rco.core import build, canon, gitread, imports, textio
from rco.ci.check import Finding
from rco.registry import entry_points
from rco.core.forest_model import Forest, ForestEntry, Owns, forest_to_obj
from rco.core.model import Kind, Map, Module, Tree, walk
from rco.core.output import Exit

_OWN_KINDS = {Kind.COMMAND: "commands", Kind.TABLE: "tables", Kind.VIEW: "tables",
              Kind.ROUTE: "routes"}


def _sccs(nodes: list[str], edges: Mapping[str, tuple[str, ...]]) -> list[list[str]]:
    """Strongly connected components by an iterative lowlink walk; components in reverse topological order (sinks first)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(edges.get(root, ())))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            nxt = next(it, None)
            if nxt is not None:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(edges.get(nxt, ()))))
                elif nxt in on:
                    low[v] = min(low[v], index[nxt])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(sorted(comp))
    return out


def layers(ids: list[str], edges: Mapping[str, tuple[str, ...]]) -> tuple[dict[str, int], list[str]]:
    """Layer per module (0 = imports nothing in the repo) and one note per cycle."""
    comps = _sccs(sorted(ids), edges)
    comp_of = {m: i for i, c in enumerate(comps) for m in c}
    layer_of_comp: dict[int, int] = {}
    for i, comp in enumerate(comps):  # sinks first, so every dependency is done
        deps = {comp_of[d] for m in comp for d in edges.get(m, ()) if comp_of[d] != i}
        layer_of_comp[i] = 1 + max((layer_of_comp[d] for d in deps), default=-1)
    notes = [f"cycle: {' '.join(c)}" for c in comps if len(c) > 1]
    return {m: layer_of_comp[comp_of[m]] for m in ids}, sorted(notes)


def _owns(t: Tree) -> tuple[Owns, set[str]]:
    got: dict[str, set[str]] = {"commands": set(), "tables": set(), "routes": set()}
    top_cmds: set[str] = set()
    for _key, n in walk(t):
        slot = _OWN_KINDS.get(n.kind)
        if slot:
            got[slot].add(n.name)
            if n.kind is Kind.COMMAND and " " not in n.name:
                top_cmds.add(n.name)
    return Owns(*(tuple(sorted(got[s])) for s in ("commands", "tables", "routes"))), top_cmds


def compute_forest(m: Map, edges: Mapping[str, tuple[str, ...]],
                   sources: Mapping[str, bytes]) -> Forest:
    """Forest of m: layer, depends_on/used_by mirrors, entry points, owns. No prose.

    sources is used only for entry points (each language's rule in rco.registry).
    """
    ids = sorted(t.module for t in m.trees)
    known = set(ids)
    deps = {i: tuple(sorted(d for d in edges.get(i, ()) if d in known and d != i)) for i in ids}
    used: dict[str, set[str]] = {i: set() for i in ids}
    for i, ds in deps.items():
        for d in ds:
            used[d].add(i)
    layer, notes = layers(ids, deps)
    paths = [p for t in m.trees for p in _tree_paths(t)]
    owner = {p: t.module for t in m.trees for p in _tree_paths(t)}
    scripts = _entry_points(paths, sources, owner)
    entries = []
    for t in sorted(m.trees, key=lambda t: t.module):
        owns, top_cmds = _owns(t)
        eps = set(scripts.get(t.module, ())) | top_cmds
        entries.append(ForestEntry(
            id=t.module, layer=layer[t.module], depends_on=deps[t.module],
            used_by=tuple(sorted(used[t.module])), entry_points=tuple(sorted(eps)),
            owns=owns, tree_hash=canon.tree_hash(t)))
    return Forest(m.sha, tuple(entries), tuple(notes))


def _entry_points(paths: list[str], sources: Mapping[str, bytes],
                  owner: Mapping[str, str]) -> dict[str, set[str]]:
    """registry.entry_points, kept by the blob ids of sources and the module of each path
    (card 1582), so a warm run reads none of the files the rules look at."""
    from rco.core.sources import Sources, paths_key
    from rco.core.views import LangReader
    if not isinstance(sources, Sources):
        return entry_points(paths, sources, owner)
    import hashlib
    ok = hashlib.sha256(textio.key_bytes(repr(sorted(owner.items())))).hexdigest()

    def compute():  # kept by the blob ids of only the files the rules read (card 1590)
        with sources.tracking() as read:
            got = {m: sorted(n) for m, n in entry_points(paths, sources, owner).items()}
        return got, read
    got = sources.reader.like(LangReader).by_reads("entry_points", [paths_key(paths), ok], sources, compute)
    return {m: set(n) for m, n in got.items()}


def owns_of(t: Tree) -> Owns:
    """The commands, tables and routes a module's Tree owns."""
    return _owns(t)[0]


def _tree_paths(t: Tree) -> list[str]:
    return sorted({n.path for n in t.nodes if n.path})


def read_sources(repo: Path, sha: str):
    """Code the edge rules read at sha: every registry language's files, the side files its
    entry point rule reads, and the manifests its index reads; no symlinks, no submodules.

    A Sources: a path is read from git only when a rule asks for its bytes (card 1582)."""
    from rco.core.sources import Sources
    from rco.core.edges import is_manifest
    from rco.registry import lang_of, side_file
    ents = [e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
            and (lang_of(e.path) or side_file(e.path) or is_manifest(e.path))]
    return Sources(repo, ents)


def build_forest(repo: Path, sha: str) -> Forest:
    """Forest of a commit, computed on the fly from git (no store)."""
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:  # one facts store for the whole build (card 1582)
        with facts_scope():
            return build_forest(repo, sha)
    m = build.build_map(repo, sha)
    sources = read_sources(repo, sha)
    return compute_forest(m, imports.module_edges(map_modules(m), sources), sources)


def map_modules(m: Map) -> tuple[Module, ...]:
    """The modules of a Map, with every path its Trees name (from git, so complete)."""
    return tuple(Module(t.module, tuple(sorted({n.path for n in t.nodes if n.path})))
                 for t in m.trees)


def compare_edges(claimed: Forest, actual: Forest) -> tuple[Finding, ...]:
    """`edge` findings: an import edge the claimed Forest lacks or invents."""
    c = {e.id: set(e.depends_on) for e in claimed.entries}
    a = {e.id: set(e.depends_on) for e in actual.entries}
    out = []
    for mod in sorted(set(c) | set(a)):
        for d in sorted(a.get(mod, set()) - c.get(mod, set())):
            out.append(Finding("edge", f"edge:{mod}->{d}", mod, "in code, not in forest"))
        for d in sorted(c.get(mod, set()) - a.get(mod, set())):
            out.append(Finding("edge", f"edge:{mod}->{d}", mod, "claimed, not in code"))
    return tuple(out)


@dataclass(frozen=True)
class ForestReport:
    forest: Forest

    def to_obj(self) -> dict:
        return forest_to_obj(self.forest)

    def to_markdown(self) -> str:
        return forest_markdown(self.forest)

    def exit_code(self) -> Exit:
        return Exit.OK


def entry_line(e: ForestEntry) -> str:
    parts = [f"- {e.id} (layer {e.layer})"]
    if e.depends_on:
        parts.append(f"(depends on: {', '.join(e.depends_on)})")
    if e.used_by:
        parts.append(f"(used by: {', '.join(e.used_by)})")
    if e.entry_points:
        parts.append(f"(entry: {', '.join(e.entry_points)})")
    return " ".join(parts)


def forest_markdown(f: Forest) -> str:
    lines = [f"# rco forest  (SHA={f.sha[:12]})", ""]
    lines += [entry_line(e) for e in f.entries]
    if f.notes:
        lines += ["", "## Notes"] + [f"- {n}" for n in f.notes]
    return "\n".join(lines) + "\n"
