"""Prose for Forest entries (Phase 2 step 4).

Mined prose is the default (zero tokens). When nothing can be mined, prose
is derived from the Tree's facts (prose/derive.py, also zero tokens). The
LLM path (prose/llm.py) is a hook, off by default. The queue worker writes prose for a (module,
tree_hash) row only when that TreeHash is what the published pointer shows
for the module. `rco map --preload` queues only after its swap (rule 4), so any
other row was superseded and is dropped; the newer update queued its own. Staleness and name flags are computed at read
time and never stored.
"""
from __future__ import annotations

from pathlib import Path

from rco.core import canon, gitread, textio
from rco.core.reader import BaseReader
from rco.core.forest_model import DEFAULT_POINTER, Prose, ProseSource
from rco.core.model import Module, Tree
from rco.prose.check import unknown_names
from rco.prose.derive import DERIVED_PROMPT_VERSION, module_prose
from rco.prose.mine import mine
from rco.store import NodeKind, Store


class ProseReader(BaseReader):
    """The prose a file can be mined for, kept by its path and blob id (card 1594 step 5).

    A Python file's module docstring, or a README's first paragraph: what prose.mine reads
    of it. The README's paragraph is derived, so the README text itself is not stored."""

    name = "prose_mined"
    code = ("rco.prose.mine",)

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]

    def build(self, path, data, **ctx):
        from pathlib import PurePosixPath
        from rco.prose.mine import _README, docstring
        if _README.match(PurePosixPath(path).name):
            from rco.prose.mine import first_paragraph
            return first_paragraph(textio.decode_outside(data))
        return docstring(data)

    def per_file(self, view, sources, paths, parts, compute, code=()):
        """path -> compute(path, bytes), each kept under view by parts(path) (the path and its
        blob id, plus what else the value depends on): what sources.per_blob did, through the
        reader. Stored paths are not read; the misses are read in one batch."""
        paths = list(paths)
        return self.views(view, {q: list(parts(q)) for q in paths},
                          lambda q: compute(q, sources[q]), code, prefetch=sources.fetch)


def _sources(repo: Path, sha: str, files: tuple[str, ...]) -> dict[str, str]:
    from rco.core.sources import Sources
    want = set(files)
    ents = [e for e in gitread.ls_tree(repo, sha) if e.path in want
            and e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    sources = Sources(repo, ents)
    return sources.reader.like(ProseReader).get(sources, [e.path for e in ents])


def drain_queue(repo: Path, store: Store, name: str = DEFAULT_POINTER) -> int:
    """Write prose for queued (module, tree_hash) rows of published SHAs; returns rows written."""
    rows = store.queued()  # before the pointer: every row here was queued at or before it
    sha = store.get_pointer(name)
    if sha is None:
        return 0  # nothing published: write nothing
    published = {r.module: r for r in store.list_by_sha(sha)}
    done = 0
    for module, tree_hash in rows:
        row = published.get(module)
        if row is None or row.tree_hash != tree_hash:
            # update queues only after its swap (rule 4), so a row that does not
            # match the pointer was superseded; the newer update queued its own.
            # Either way no prose is written for a TreeHash the pointer does not show.
            store.dequeue(module, tree_hash)
            continue
        obj = store.get_node(NodeKind.TREE, row.module_hash)
        if obj is None:
            continue
        tree = canon.tree_from_obj(obj)
        files = tuple(sorted({n.path for n in tree.nodes if n.path}))
        text = mine(Module(module, files), _sources(repo, sha, files))
        prose = Prose(text, ProseSource.MINED, tree_hash)
        if not text:
            prose = derived_prose(tree, tree_hash)
        # the pointer may have moved on while the prose was mined (another
        # update published a newer sha); the store checks it in the write's
        # own transaction, so a late write never becomes the newest prose
        if store.put_prose(module, prose, published=name):
            done += 1
        store.dequeue(module, tree_hash)
    return done


def derived_prose(tree: Tree, tree_hash: str) -> Prose:
    """Prose derived from the Tree alone: what it defines and owns."""
    from rco.core.forest import owns_of
    o = owns_of(tree)
    return Prose(module_prose(tree, o.commands, o.tables, o.routes), ProseSource.DERIVED,
                 tree_hash, prompt_version=DERIVED_PROMPT_VERSION)


def flags(prose: Prose | None, tree: Tree) -> tuple[str, ...]:
    """Names the prose cites that are not in the Tree; () means the prose checks out."""
    return () if prose is None else unknown_names(prose.text, tree)
