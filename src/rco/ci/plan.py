"""Simple merge planning (`rco merge-check --order BRANCH BRANCH...`, code MP).

Deterministic, read-only, no LLM: nothing is merged, rebased or pushed.
Each branch's changes are read from its own merge-base with the target
(`--onto`, default: the default branch), so target commits made between two
branches' cut points never count as either branch's change (card 1406);
`--base` overrides that base for every branch. Pairs compare those change
sets. Per branch the plan reads, from git:

- the changed files (merge-base with the target -> branch);
- the contract changes (rco diff BASE branch: signatures, fields, flags,
  columns, routes; doc-only changes are left out);
- the modules whose Tree changed (TreeHash differs), and the Forest of the
  branch head (which module depends on which).

For each ordered pair (A, B) it reports what A changes that B uses:

- text conflicts: the files `git merge-tree --write-tree` leaves conflicted
  when the two heads merge (a file both changed in different places is no
  conflict; those are listed as files both changed);
- uses: lines in B's changed files that reference a symbol whose contract
  A changed or removed, resolved by rco.core.refs (qualified, every bundled
  language); a symbol A only added is not a use;
- module dependencies: a module B changed that depends, in B's Forest, on
  a module where A changed or removed a contract, when no use above
  explains it;
- tests: test files that reach both A's and B's changed files through
  in-repo imports at BASE, A or B (the rco tests graph); run them on the
  merged result.

Merge order: B after A when B uses or depends on A's changes or is stacked
on A (has all of A's commits), layered like
the Forest (layer 0 first). A cycle is listed and its branches share a layer.

What it cannot prove is listed in every report (`LIMITS`): a body change
with an unchanged contract, calls the reference index does not resolve,
and a clean report never means the merge result behaves.
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from rco.ci import affected
from rco.core import textio, build, canon, diff, gitread, imports, refs
from rco.core.forest import compute_forest, layers, map_modules
from rco.core.output import Exit, UsageError, counted

SCHEMA_PLAN = "rco.merge-check.order/1"
CAP = 10   # entries of one list shown without --detail

LIMITS = (
    "a function body changed under an unchanged contract is not a finding; "
    "it shows only through the shared tests",
    "references the index does not resolve are not seen: calls across languages, "
    "dynamic dispatch, run-time imports, positional constructor arguments",
    "text conflicts are git merge-tree's; files changed on one side only may still "
    "conflict in behavior",
    "a clean pair is no proof the merged result works: run the listed tests on it",
)


@dataclass(frozen=True, slots=True)
class Side:
    branch: str
    sha: str
    changed: tuple[str, ...]
    changes: tuple[diff.Change, ...]   # contract changes, no doc-only
    modules: tuple[str, ...]           # modules whose Tree changed
    touched: tuple[str, ...]           # modules owning a changed file
    breaking: tuple[str, ...]          # modules owning a changed or removed contract
    unseen: tuple[str, ...]            # changed files the import graph cannot see readers of
    why: tuple[str, ...] = ()          # per unseen file, the reason rco tests runs every test


@dataclass(frozen=True, slots=True)
class Pair:
    first: str    # A: the branch whose changes are used
    then: str     # B: the branch that uses them
    base: str     # merge-base of this pair, or --base when given
    overlap: tuple[str, ...]
    uses: tuple[tuple[str, str], ...]          # (qualname changed by A, "file:line" in B)
    module_deps: tuple[tuple[str, str], ...]   # (B module, A module it depends on)
    tests: tuple[str, ...]
    contains: bool = False                     # B's history already has all of A (stacked)
    conflicts: tuple[str, ...] = ()            # files git merge-tree leaves conflicted

    @property
    def depends(self) -> bool:
        return bool(self.uses or self.module_deps or self.contains)

    @property
    def clean(self) -> bool:
        return not (self.conflicts or self.depends)


@dataclass(frozen=True, slots=True)
class Plan:
    base: str
    onto: str | None   # the target each branch's merge-base is taken with; None with --base
    sides: tuple[Side, ...]
    pairs: tuple[Pair, ...]
    order: tuple[tuple[str, ...], ...]   # merge layers, first layer first
    notes: tuple[str, ...]
    rebase: tuple[str, ...] = ()         # in this order, branches that conflict with one merged before
    detail: bool = True                  # False (the CLI default): each long list is cut to CAP entries

    def _cut(self, items: Sequence) -> list:
        return list(items) if self.detail else list(items[:CAP])

    def _more(self, items: Sequence) -> list[str]:
        n = len(items) - CAP
        return [] if self.detail or n <= 0 else [f"- ... and {n} more (--detail lists all)"]

    def _capped(self, p: "Pair") -> dict[str, int]:
        lists = {"overlap": p.overlap, "uses": p.uses, "module_deps": p.module_deps, "tests": p.tests}
        return {k: len(v) for k, v in lists.items() if not self.detail and len(v) > CAP}

    def to_obj(self) -> dict:
        return {
            "schema": SCHEMA_PLAN, "base": self.base, "onto": self.onto,
            "branches": [{"branch": s.branch, "sha": s.sha, "changed": list(s.changed),
                          "modules": list(s.modules), "touched": list(s.touched),
                          "breaking": list(s.breaking), "unseen": list(s.unseen),
                          "changes": [{"op": c.op, "key": c.key, "kind": c.kind, "path": c.path,
                                       "before": c.before, "after": c.after} for c in s.changes]}
                         for s in self.sides],
            "pairs": [{"first": p.first, "then": p.then, "base": p.base,
                       "clean": p.clean, "contains": p.contains,
                       "overlap": self._cut(p.overlap), "conflicts": list(p.conflicts),
                       "uses": [{"symbol": q, "at": at} for q, at in self._cut(p.uses)],
                       "module_deps": [{"module": b, "depends_on": a}
                                       for b, a in self._cut(p.module_deps)],
                       "tests": self._cut(p.tests),
                       **({"cut_from": self._capped(p)} if self._capped(p) else {})}
                      for p in self.pairs],
            "order": [list(layer) for layer in self.order],
            "needs_rebase": list(self.rebase),
            "notes": list(self.notes), "limits": list(LIMITS),
        }

    def to_markdown(self) -> str:
        onto = f", onto={self.onto[:12]}" if self.onto else ""
        out = [f"# rco merge-check --order  (base={self.base[:12]}{onto}, plan only: nothing is merged or pushed)", ""]
        out += ["## Merge order", ""]
        out += [f"{i + 1}. {', '.join(f'`{b}`' for b in layer)}" for i, layer in enumerate(self.order)]
        out += [f"- {n}" for n in self.notes]
        out += ["", _rebase_line(self.rebase)]
        out += ["", "## Summary", ""] + self._summary()
        for s in self.sides:
            out += ["", f"## {s.branch} ({s.sha[:12]})",
                    f"{counted(len(s.changed), 'changed file')}, "
                    f"{counted(len(s.changes), 'contract change')}, "
                    f"Tree changed in: {', '.join(f'`{m}`' for m in s.modules) or 'none'}"]
            if s.unseen:
                out += ["", "rco cannot see who reads these files (run all tests on a merge "
                        "with this branch if one matters):"]
                out += [f"- `{u}`" + (f": {w}" if w else "")
                        for u, w in zip(s.unseen, s.why or ("",) * len(s.unseen))]
        shown: set[frozenset[str]] = set()  # tests are listed once per unordered pair
        for p in self.pairs:
            two = frozenset((p.first, p.then))
            if p.clean and not p.overlap and (not p.tests or two in shown):
                continue
            out += ["", f"## `{p.then}` against `{p.first}`"
                    + (" (clean)" if p.clean else "")
                    + f"  (base={p.base[:12]})"]
            if p.contains:
                out += ["", f"`{p.then}` is stacked on `{p.first}` (has all its commits)."]
            if p.conflicts:
                out += ["", "text conflicts (git merge-tree):"] + [f"- `{f}`" for f in p.conflicts]
            if p.overlap:
                out += (["", "files changed on both:"] + [f"- `{f}`" for f in self._cut(p.overlap)]
                        + self._more(p.overlap))
            if p.uses:
                out += ["", f"`{p.then}` uses what `{p.first}` changed:"]
                out += [f"- `{q}` at `{at}`" for q, at in self._cut(p.uses)] + self._more(p.uses)
            if p.module_deps:
                out += ["", f"modules `{p.then}` changed that depend on a Tree `{p.first}` changed:"]
                out += ([f"- `{b}` -> `{a}`" for b, a in self._cut(p.module_deps)]
                        + self._more(p.module_deps))
            if p.tests and two not in shown:
                shown.add(two)
                out += ["", "tests that see both sides (run on the merged result):"]
                out += [f"- `{t}`" for t in self._cut(p.tests)] + self._more(p.tests)
        out += ["", "## Cannot prove", ""] + [f"- {x}" for x in LIMITS]
        return "\n".join(out) + "\n"

    def _summary(self) -> list[str]:
        bad = [p for p in self.pairs if not p.clean]
        out = [f"{len(self.sides)} branches, {counted(len(self.pairs), 'ordered pair')}, "
               f"{counted(len(bad), 'pair')} with text conflicts."]
        out += [f"- `{p.then}` against `{p.first}`: {counted(len(p.conflicts), 'conflicting file')}"
                for p in bad]
        if any(self._capped(p) for p in self.pairs):
            out += ["", f"Lists are cut to {CAP} entries; pass --detail for all of them."]
        return out

    def exit_code(self) -> Exit:
        return Exit.OK if all(p.clean for p in self.pairs) else Exit.FINDINGS


@dataclass(frozen=True, slots=True)
class _Head:
    side: Side
    entries: tuple[gitread.Entry, ...]
    sources: Mapping[str, bytes]
    owner: Mapping[str, str]                    # path -> module at the branch head
    deps: Mapping[str, tuple[str, ...]]         # module -> modules it depends on
    graph: Mapping[str, tuple[str, ...]]        # file import graph at the branch head


def _graph(repo: Path, entries: tuple[gitread.Entry, ...]) -> Mapping[str, tuple[str, ...]]:
    paths, sources = affected._code_sources(repo, entries)
    return imports.file_graph(paths, sources, local=True)


def _hashes(m) -> dict[str, str]:
    return {t.module: canon.tree_hash(t) for t in m.trees}


def _side(repo: Path, branch: str, base: str, base_entries, progress: str = "rco merge-check") -> _Head:
    sha = gitread.resolve(repo, branch)
    entries = gitread.ls_tree(repo, sha)
    changed = tuple(diff.changed_paths(base_entries, entries))
    changes = tuple(c for c in diff.diff(repo, base, sha, progress=progress).changes
                    if c.op != "doc")
    bmap = build.build_map(repo, base, list(changed)) if changed else None
    before = _hashes(bmap) if bmap else {}
    full = build.build_map(repo, sha)
    after = _hashes(full)
    owner = {n.path: t.module for t in full.trees for n in t.nodes if n.path}
    touched = {owner[p] for p in changed if p in owner}
    modules = tuple(sorted(mod for mod in (set(before) | touched)
                           if before.get(mod) != after.get(mod)))
    sources = diff.code_sources(repo, entries)
    from rco.core.forest import read_sources
    fsrc = read_sources(repo, sha)
    forest = compute_forest(full, imports.module_edges(map_modules(full), fsrc), fsrc)
    deps = {e.id: e.depends_on for e in forest.entries}
    base_owner = {n.path: t.module for t in bmap.trees for n in t.nodes if n.path} if bmap else {}
    breaking = tuple(sorted({owner.get(c.path) or base_owner.get(c.path) for c in changes
                             if c.op != "added"} - {None}))
    # the same text `rco tests` reads, so a Dockerfile change is infra here when it is there
    _, _, _, reasons = affected.select(list(changed), [e.path for e in entries], (), (),
                                       [sources], affected.ci_text(repo, entries))
    unseen = tuple(r.split(": ", 1)[0] for r in reasons)
    why = tuple(r.split(": ", 1)[1] if ": " in r else "" for r in reasons)
    side = Side(branch, sha, changed, changes, modules, tuple(sorted(touched)), breaking, unseen,
                why)
    return _Head(side, entries, sources, owner, deps, _graph(repo, entries))


def _pair(repo: Path, a: _Head, b: _Head, base_graph, head_paths_ab, base: str,
          conflicts: tuple[str, ...] = ()) -> Pair:
    A, B = a.side, b.side
    overlap = tuple(sorted(set(A.changed) & set(B.changed)))
    # a symbol A only added cannot break a use in B: B can name it only by
    # defining it too, which shows as files changed on both sides
    want = {refs.Target(c.path, diff._qn(c)): diff._qn(c)
            for c in A.changes if c.kind in _PY and c.op != "added"}
    uses: set[tuple[str, str]] = set()
    if want and B.changed:
        defs = build.build_map(repo, B.sha, sorted({t.path for t in want}))
        for t, locs in refs.references(set(want), defs, b.sources, in_files=B.changed).items():
            uses |= {(want[t], loc) for loc in locs}
    explained = {b.owner.get(at.rsplit(":", 1)[0]) for _, at in uses}
    mods = set(A.breaking)
    module_deps = tuple(sorted((m, d) for m in B.touched if m not in explained
                               for d in b.deps.get(m, ()) if d in mods))
    graphs = (base_graph, a.graph, b.graph)
    _, ta, _, _ = affected.select(list(A.changed), head_paths_ab, graphs)
    _, tb, _, _ = affected.select(list(B.changed), head_paths_ab, graphs)
    tests = tuple(sorted(set(ta) & set(tb)))
    contains = A.sha != B.sha and gitread.merge_base(repo, A.sha, B.sha) == A.sha
    return Pair(A.branch, B.branch, base, overlap, tuple(sorted(uses, key=_loc_key)),
                module_deps, tests, contains, conflicts)


def _fewest_rebases(names: Sequence[str], layer: Mapping[str, int],
                    text: Mapping[frozenset[int], tuple[str, ...]]) -> tuple[tuple[str, ...], ...]:
    """Layers in Forest order; inside a layer, the branch with the fewest text conflicts first,
    so the one that conflicts with the most merges last and alone needs a rebase (card 1541)."""
    def partners(n: str) -> int:
        i = names.index(n)
        return sum(1 for k, files in text.items() if files and i in k)
    return tuple(tuple(sorted((n for n in names if layer[n] == i), key=lambda n: (partners(n), n)))
                 for i in range(max(layer.values()) + 1))


def _needs_rebase(names: Sequence[str], order: tuple[tuple[str, ...], ...],
                  text: Mapping[frozenset[int], tuple[str, ...]]) -> tuple[str, ...]:
    """Branches that, merged in this order, text-conflict with a branch merged before them."""
    flat = [n for step in order for n in step]
    return tuple(n for k, n in enumerate(flat)
                 if any(text.get(frozenset((names.index(n), names.index(m)))) for m in flat[:k]))


def _rebase_line(rebase: tuple[str, ...]) -> str:
    if not rebase:
        return "In this order no branch needs a rebase for a text conflict."
    return ("In this order (top to bottom, left to right) these need a rebase after the branches "
            "before them merge: " + ", ".join(f"`{b}`" for b in rebase) + ". Branches in one step "
            "do not use each other; the one with the most text conflicts merges last.")


def _loc_key(u: tuple[str, str]) -> tuple[str, str, int]:
    f, _, line = u[1].rpartition(":")
    return (u[0], f, int(line))


_PY = frozenset(k.value for k in diff._PY_KINDS)


def plan(repo: Path, branches: Sequence[str], base: str | None = None,
         progress: str = "rco merge-check", onto: str | None = None) -> Plan:
    """The merge plan. One memo scope and one facts store for the run, so a blob read, a tree
    listing or a file's nodes is made once however many branches and pairs ask for it."""
    from rco.core import memo
    from rco.store.facts import active as facts_active, scope as facts_scope
    if not memo.active():
        with memo.scope():
            return plan(repo, branches, base, progress, onto)
    if facts_active() is None:
        with facts_scope():
            return plan(repo, branches, base, progress, onto)
    facts = facts_active()
    if not facts.in_batch():
        with facts.batch():
            return plan(repo, branches, base, progress, onto)
    return _plan(repo, branches, base, progress, onto)


def _plan(repo: Path, branches: Sequence[str], base: str | None, progress: str,
          onto: str | None) -> Plan:
    if len(branches) < 2 or len(set(branches)) != len(branches):
        raise UsageError("plan needs two or more distinct BRANCHes")
    t0 = time.perf_counter()
    shas = [gitread.resolve(repo, b) for b in branches]
    if base is None:
        common = shas[0]
        for s in shas[1:]:
            common = gitread.merge_base(repo, common, s)
        forced = None
        target = gitread.resolve(repo, onto or gitread.default_branch(repo, gitread.ONTO_HINT))
        bases = [gitread.merge_base(repo, target, s) for s in shas]
    else:
        common = gitread.resolve(repo, base)
        forced = common
        target = None
        bases = [forced] * len(shas)
    # each branch's change set comes from its merge-base with the target (or --base)
    cache: dict[tuple[str, str], _Head] = {}
    trees: dict[str, tuple[gitread.Entry, ...]] = {}
    graphs: dict[str, Mapping[str, tuple[str, ...]]] = {}

    def entries_at(sha: str) -> tuple[gitread.Entry, ...]:
        if sha not in trees:
            trees[sha] = gitread.ls_tree(repo, sha)
        return trees[sha]

    def graph_at(sha: str, ents: tuple[gitread.Entry, ...]):
        if sha not in graphs:
            graphs[sha] = _graph(repo, ents)
        return graphs[sha]

    def head(branch: str, base_sha: str) -> _Head:
        key = (branch, base_sha)
        if key not in cache:
            cache[key] = _side(repo, branch, base_sha, entries_at(base_sha), progress)
        return cache[key]

    heads = [head(b, bases[i]) for i, b in enumerate(branches)]
    pairs = []
    text: dict[frozenset[int], tuple[str, ...]] = {}   # git's verdict, once per unordered pair
    for i, a in enumerate(heads):
        for j, b in enumerate(heads):
            if i == j:
                continue
            pb = forced if forced is not None else gitread.merge_base(repo, shas[i], shas[j])
            paths = sorted({e.path for e in a.entries} | {e.path for e in b.entries})
            key = frozenset((i, j))
            if key not in text:
                text[key] = gitread.merge_conflicts(repo, shas[i], shas[j])
            pairs.append(_pair(repo, a, b, graph_at(pb, entries_at(pb)), paths, pb, text[key]))
    names = [h.side.branch for h in heads]
    edges = {n: tuple(sorted({p.first for p in pairs if p.then == n and p.depends})) for n in names}
    layer, cycles = layers(names, edges)
    order = _fewest_rebases(names, layer, text)
    notes = tuple(c.replace("cycle:", "cycle (each uses the other; merge together or split):")
                  for c in cycles)
    textio.Output.stderr(f'{progress}: {len(names)} branches, {sum((not p.clean for p in pairs))} pairs with findings in {time.perf_counter() - t0:.3f}s')
    from rco.core.record import note_merge_check, overlap_paths
    note_merge_check(overlap_paths(*(p.overlap for p in pairs)))
    return Plan(common, target, tuple(h.side for h in heads), tuple(pairs), order, notes,
                _needs_rebase(names, order, text))
