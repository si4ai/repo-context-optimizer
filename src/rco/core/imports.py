"""Import edges between in-repo modules (Phase 2 step 2).

Each language's rule (rco.lang.<language>, picked through rco.registry)
gives the in-repo files one file imports; this module turns them into the
file graph and the module graph.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from rco.core.model import Module
from rco.core.modules import module_of


def file_graph(paths: Sequence[str], sources: Mapping[str, bytes],
               local: bool = False, only: Iterable[str] | None = None
               ) -> dict[str, tuple[str, ...]]:
    """Repo path -> sorted in-repo paths it imports, for every code file in sources.

    only limits the keys to those files (their imports still resolve repo-wide).
    """
    from contextlib import nullcontext
    from rco.core.edges import file_edges_blobs, file_edges_many, lazy_facts, repo_facts
    from rco.core.sources import Sources
    from rco.registry import lang_of
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return file_graph(paths, sources, local, only)
    from rco.core.edges import facts_digest
    store = facts_active()
    writer = store.batch() if store is not None else nullcontext()
    out: dict[str, tuple[str, ...]] = {}
    with writer:  # the per-file index facts are put in the same one commit
        names = [p for p in sorted(sources if only is None else set(only) & set(sources))
                 if lang_of(p)]
        if isinstance(sources, Sources):  # kept by blob id: a stored file is not read (card 1582)
            facts, digest = lazy_facts(paths, sources)
            return dict(file_edges_blobs(names, sources, facts, digest, local))
        facts = repo_facts(frozenset(paths), sources)
        digest = facts_digest(facts)
        found = file_edges_many([(p, sources[p]) for p in names], facts, local, digest=digest)
        for p in names:
            out[p] = found[p]
    return out


def file_externals(paths: Sequence[str], sources: Mapping[str, bytes], only: Iterable[str] | None = None
                   ) -> dict[str, tuple[str, ...]]:
    """Repo path -> sorted normalized external imports (packages, crates, namespaces), for every code
    file in sources that has a rule (card 1623). A language's rule reads the same scanned code its
    edge rule reads. Over a Sources, a file whose names are stored is not read again."""
    from rco.core.edges import file_externals_blobs, has_externals, lazy_facts, repo_facts
    from rco.core.edges import file_externals as one
    from rco.core.sources import Sources
    from rco.store.facts import active as facts_active, scope as facts_scope
    store = facts_active()
    if store is None:
        with facts_scope():
            return file_externals(paths, sources, only)
    names = [p for p in sorted(sources if only is None else set(only) & set(sources))
             if has_externals(p)]
    with store.batch():  # the per-file index facts are put in the same one commit
        if isinstance(sources, Sources):
            facts, digest = lazy_facts(paths, sources)
            return dict(file_externals_blobs(names, sources, facts, digest))
        facts = repo_facts(frozenset(paths), sources)
        return {p: one(p, sources[p], facts) for p in names}


def module_edges(modules: Sequence[Module], sources: Mapping[str, bytes]
                 ) -> dict[str, tuple[str, ...]]:
    """Module id -> sorted ids of in-repo modules it imports (itself excluded).

    sources maps repo-relative path to file bytes at one SHA. Every module
    in modules gets a key, with () when it imports nothing in the repo.
    """
    from contextlib import nullcontext
    from rco.core.edges import file_edges_blobs, file_edges_many, lazy_facts, repo_facts
    from rco.core.sources import Sources
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return module_edges(modules, sources)
    owner = {p: m.id for m in modules for p in m.files}
    from rco.core.edges import facts_digest
    store = facts_active()
    writer = store.batch() if store is not None else nullcontext()
    out: dict[str, set[str]] = {m.id: set() for m in modules}
    with writer:  # the per-file index facts are put in the same one commit
        wanted = sorted({p for m in modules for p in m.files if p in sources})
        if isinstance(sources, Sources):  # kept by blob id: a stored file is not read (card 1582)
            facts, digest = lazy_facts(owner, sources)
            edges = file_edges_blobs(wanted, sources, facts, digest)
        else:
            facts = repo_facts(frozenset(owner), sources)
            digest = facts_digest(facts)
            edges = file_edges_many([(p, sources[p]) for p in wanted], facts, digest=digest)
        for m in modules:
            for p in m.files:
                if p not in sources:
                    continue
                for t in edges[p]:
                    tid = owner.get(t, module_of(t))
                    if tid != m.id and tid in out:
                        out[m.id].add(tid)
    return {k: tuple(sorted(v)) for k, v in sorted(out.items())}
