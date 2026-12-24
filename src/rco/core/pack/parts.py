"""the --for files' own parts in `rco map`: outline, changed nodes and call sites (split from core/pack.py, card 1619)."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from rco.core import build, canon, gitread, imports, textio
from rco.core.reader import GitSource
from rco.core.contract import call_sites, first_use
from rco.core.forest_model import CallSite, FilePart
from rco.core.model import Map, Node

from rco.core.pack.import_rank import _dir_distance


def _call_sites(repo: Path, base: str, fps: Sequence[str], paths: Sequence[str],
                sources) -> list[CallSite]:
    """_call_sites_of, kept by blob ids (card 1582): the --for files at base and every code
    file at the pack's SHA are named by blob, so a stored answer reads no file."""
    from rco.core.sources import Sources, paths_key
    from rco.core.views import ContractReader
    if not isinstance(sources, Sources):
        return _call_sites_of(repo, base, fps, paths, sources)
    base_blobs = {e.path: e.blob for e in gitread.ls_tree(repo, base) if e.path in set(fps)}
    got = sources.reader.like(ContractReader).cached(
        "call_sites", [sorted(fps), sorted(base_blobs.items()), paths_key(paths), sources.key()],
        lambda: [[c.path, c.line, c.name, c.text] for c in _call_sites_of(repo, base, fps, paths, sources)],
        code=("rco.core.pack", "rco.core.contract"))
    return [CallSite(*c) for c in got]


def _changed(before: frozenset[tuple], after: frozenset[tuple]) -> frozenset[str]:
    """changed_names, from the two public contracts instead of the two files' bytes."""
    b: dict[tuple[str, str], set[tuple]] = {}
    a: dict[tuple[str, str], set[tuple]] = {}
    for table, contract in ((b, before), (a, after)):
        for k, q, sig, attrs in contract:
            table.setdefault((k, q), set()).add((sig, attrs))
    names: set[str] = set()
    for key in set(b) | set(a):
        if b.get(key) != a.get(key):
            qn = key[1]
            names.add(qn)
            tail = qn.replace(" ", ".").rsplit(".", 1)[-1]
            if tail:
                names.add(tail)
    return frozenset(names)


def _contracts(repo: Path, base: str, have: Sequence[str], fps: Sequence[str], sources):
    """(base, head) public contracts of the --for files, through ContractReader when sources
    is a Sources (a stored contract reads no file); else from the bytes, as before."""
    from rco.core.outline import ContractReader
    from rco.core.sources import Sources
    if isinstance(sources, Sources):
        reader = sources.reader.like(ContractReader)
        ents = [e for e in gitread.ls_tree(repo, base) if e.path in set(have)]
        base_contract = reader.contracts(Sources(repo, ents, reader=sources.reader), have)
        return base_contract, reader.contracts(sources, [p for p in fps if p in sources])
    base_ents = {e.path: e.blob for e in gitread.ls_tree(repo, base)
                 if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)}
    raw = GitSource(repo).read([base_ents[p] for p in have])
    base_data = {p: raw[base_ents[p]] for p in have}
    from rco.core.contract import public_contract
    return ({p: public_contract(p, base_data.get(p)) for p in fps},
            {p: public_contract(p, sources.get(p)) for p in fps if p in sources})


def _call_sites_of(repo: Path, base: str, fps: Sequence[str], paths: Sequence[str],
                   sources: dict[str, bytes]) -> list[CallSite]:
    """Call sites of the --for files' changed public names.

    A changed name is one whose public contract differs between base and the
    pack's SHA (rco.core.contract.changed_names, the definition replay and
    metrics count). An importer is a file whose imports (the same file graph
    replay uses) name a --for file with a changed name, other than a --for
    file or a file a --for file imports. Each (importer, name) gives one line,
    its first use; importers nearest a --for file first, then by path.
    """
    base_ents = {e.path: e.blob for e in gitread.ls_tree(repo, base)
                 if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)}
    have = [p for p in fps if p in base_ents]
    base_contract, head_contract = _contracts(repo, base, have, fps, sources)
    names = {p: _changed(base_contract.get(p, frozenset()), head_contract[p])
             for p in fps if p in head_contract}
    names = {p: n for p, n in names.items() if n}
    if not names:
        return []
    graph = imports.file_graph(sorted(paths), sources)
    skip = set(fps) | {q for p in fps for q in graph.get(p, ())}
    by: dict[str, list[str]] = {}
    for q, dests in graph.items():
        if q not in skip:
            hit = [d for d in dests if d in names]
            if hit:
                by[q] = hit
    order = sorted(by, key=lambda q: (min(_dir_distance(d, q) for d in by[q]), q))
    calls: list[CallSite] = []
    for q in order:
        text = textio.decode_outside(sources[q])
        wanted: set[str] = set()
        for d in by[q]:
            wanted |= names[d]
        found = call_sites(text, wanted)
        for n in found:
            use = first_use(text, n)
            if use is not None:
                calls.append(CallSite(q, use[0], n, use[1]))
    return calls


def _node_table(nodes: Sequence[Node]) -> dict[tuple[str, ...], dict]:
    """Each node by its names from the top node down; the value is its object without children."""
    out: dict[tuple[str, ...], dict] = {}

    def go(ns: Sequence[Node], above: tuple[str, ...]) -> None:
        for n in ns:
            key = (*above, n.name)
            o = canon.node_to_obj(n)
            o.pop("children", None)
            out.setdefault(key, o)
            go(n.children, key)
    go(nodes, ())
    return out


def _parts(repo: Path, base: str | None, fps: Sequence[str], m: Map,
           code: dict[str, bytes]) -> list[FilePart]:
    """The --for files' outlined nodes, and the ones that changed against base (card 1390).

    The nodes are the file's nodes in the map's Trees (stored or built). With
    a base, changed and removed compare the file's nodes at base with its
    nodes now, extracted the same way. A --for path that is not a file at the
    SHA has no part.
    """
    stored: dict[str, list[Node]] = {}
    for t in m.trees:
        for n in t.nodes:
            if n.path in fps:
                stored.setdefault(n.path, []).append(n)
    base_ents: dict[str, str] = {}
    if base is not None:
        base_ents = {e.path: e.blob for e in gitread.ls_tree(repo, base)
                     if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)}
    out: list[FilePart] = []
    for p in fps:
        if p not in stored and p not in code:
            continue
        nodes = tuple(stored.get(p, ()))
        if base is None:
            out.append(FilePart(p, None, nodes))
            continue
        # the nodes of a file come from the facts store by blob id when it holds them: no read (card 1582)
        now = (_node_table(build.nodes_of_blob(repo, p, code.blob(p), code)) if p in code else {})
        then = (_node_table(build.nodes_of_blob(repo, p, base_ents[p])) if p in base_ents else {})
        changed = tuple(k for k in now if then.get(k) != now[k])
        removed = tuple(k for k in then if k not in now)
        out.append(FilePart(p, base, nodes, changed, removed))
    return out
