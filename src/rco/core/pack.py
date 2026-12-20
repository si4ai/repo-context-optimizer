"""`rco map` (Phase 2 step 5, README slice 5, thin; forest-contract section 4; card 1388).

The map is the repo Forest and, with --for, the signatures of the files the
--for files import (one hop in the file import graph, across module
boundaries, including same-folder imports; card 1340). The --for files' own
nodes are in parts, not trees (card 1390): their outline, and with a base the
nodes that changed, so the agent looks them up instead of reading the file.
Imported files are ranked by distance from the --for files: files more --for
files import come first, then files whose directory is nearer, then by path.
Raw files are fetched on demand. With --for, the Forest holds only the owning
modules and their one-hop modules (card 1342); hop lists put test modules
after non-test modules. When the --for files import nothing in the repo and
have no call sites, the map is a one-line skip note (card 1341). With a base
(replay passes the commit's parent; a working-tree map uses HEAD), a Call
sites section gives the first use of each changed public name of a --for
file in each file that imports it (card 1360).

Without --for, the map also holds every Tree at the SHA, as stored (the
store's Tree JSON, or the same Trees built from git). There is no size cap
(card 1388): nothing is cut. `used` is the estimated
tokens of the JSON `rco map` emits (o200k_base when tiktoken is installed,
otherwise characters / 3.5; card 1343), measured from that JSON, never from
the markdown rendering.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from pathlib import Path
from collections.abc import Callable, Iterable
from typing import Sequence

from rco.core import build, canon, forest, gitread, imports, memo, modules, textio
from rco.core.reader import GitSource
from rco.core.contract import call_sites, first_use
from rco.core.forest_model import (BuiltFrom, CallSite, FilePart, ForestEntry, Pack, ProseSource,
                                   estimate_tokens, is_stale, pack_to_obj)
from rco.core.model import CONTAINERS, Kind, Map, Node, Tree
from rco.core.output import Exit
from rco.prose import derived_prose
from rco.prose.derive import call_index, with_derived_docs
from rco.registry import lang_of
from rco.core.render import node_line
from rco.store import NodeKind, Store

LINE_CAP = 100
WARN_NAMES = 10  # names shown on the "changed since this map" line
NOOP_NOTE = ("nothing to add for these files: they import no other file in the repo; "
             "look up their parts")
NOOP_NOTES = (NOOP_NOTE,)


def _dir_distance(a: str, b: str) -> int:
    """How many steps apart the directories of two repo paths are in the directory tree."""
    da, db = a.split("/")[:-1], b.split("/")[:-1]
    common = 0
    for x, y in zip(da, db):
        if x != y:
            break
        common += 1
    return (len(da) - common) + (len(db) - common)


def rank_imports(for_paths: Sequence[str], graph: dict[str, tuple[str, ...]]) -> list[str]:
    """Files the --for files import (one hop), nearest first; the --for files are left out.

    A file is nearer when more --for files import it, then when its directory is
    closer to the nearest importing --for file, then by path, so the list is deterministic.
    """
    fps = set(for_paths)
    by: dict[str, list[str]] = {}
    for f in sorted(fps):
        for t in graph.get(f, ()):
            if t not in fps:
                by.setdefault(t, []).append(f)
    return sorted(by, key=lambda t: (-len(by[t]), min(_dir_distance(f, t) for f in by[t]), t))


def _is_test_module(mid: str) -> bool:
    """A module whose id has a `test` or `tests` path component."""
    return any(part in {"test", "tests"} for part in mid.split("/"))


def _hop_key(mid: str) -> tuple[bool, str]:
    """Non-test modules first, then by id, so the list is deterministic."""
    return (_is_test_module(mid), mid)


def _one_line(e: ForestEntry) -> str:
    if e.prose is not None and e.prose.text.strip():
        text = e.prose.text.strip().splitlines()[0]
        if e.prose.source is ProseSource.DERIVED:
            text = f"layer {e.layer}; {text}"
        line = text if len(text) <= LINE_CAP else text[: LINE_CAP - 3] + "..."
        return line + (" [stale]" if is_stale(e.prose, e.tree_hash) else "")
    bits = [f"layer {e.layer}"]
    for label, names in (("commands", e.owns.commands), ("tables", e.owns.tables),
                         ("routes", e.owns.routes)):
        if names:
            bits.append(f"{len(names)} {label}")
    return ", ".join(bits)


def _name_flags(notes: Sequence[str]) -> dict[str, str]:
    """Turn `name-in-tree: <id>: <names>` notes written by pack() into a dict."""
    out: dict[str, str] = {}
    prefix = "name-in-tree: "
    for n in notes:
        if n.startswith(prefix):
            mid, sep, names = n[len(prefix):].partition(": ")
            if sep:
                out[mid] = names
    return out


def forest_line(e: ForestEntry, name_flags: str = "") -> str:
    s = f"- {e.id}: {_one_line(e)}"
    if e.depends_on:
        s += f" (depends on: {', '.join(e.depends_on)})"
    if e.used_by:
        s += f" (used by: {', '.join(e.used_by)})"
    if name_flags:
        s += f" [name flags: {name_flags}]"
    return s


_DOC_KINDS = (Kind.CLASS, Kind.FUNCTION, Kind.METHOD)


def _tree_lines(n: Node) -> list[str]:
    """Tree lines as `rco tree` renders them, plus `  # doc` on classes and functions."""
    out: list[str] = []
    _doc_lines(n, 0, out, "")
    return out


def _doc_lines(n: Node, depth: int, out: list[str], lang: str) -> None:
    line = "  " * depth + node_line(n, lang)
    if n.kind in _DOC_KINDS and n.doc:
        line += f"  # {n.doc}"
    out.append(line)
    if n.kind is Kind.SRCMODULE:
        lang = dict(n.attrs).get("lang", "")
    for c in n.children:
        _doc_lines(c, depth + 1, out, lang)


def built_lines(p: Pack, named: bool = True) -> list[str]:
    """The freshness header: where the map came from and, if named, what changed since."""
    b = p.built
    if b is None:
        return []
    if b.behind is None:
        where = "not on HEAD's history"
    elif b.behind == 0:
        where = "current"
    else:
        where = f"{b.behind} commit{'' if b.behind == 1 else 's'} behind HEAD"
    n = len(b.differs)
    head = b.head[:7] if b.head else "none"
    if b.source == "worktree":
        tree = "included" if n == 0 else f"included ({n} file{'' if n == 1 else 's'})"
        out = [f"# built from {p.sha[:7]} ({b.source}); HEAD {head}; {where}; working tree {tree}"]
        if named and b.differs:
            shown = ", ".join(b.differs[:WARN_NAMES])
            more = f" (+{n - WARN_NAMES} more)" if n > WARN_NAMES else ""
            out.append(f"# working tree included: {shown}{more}")
        return out
    tree = "matches" if n == 0 else f"{n} file{'' if n == 1 else 's'} differ{'s' if n == 1 else ''}"
    out = [f"# built from {p.sha[:7]} ({b.source}); HEAD {head}; {where}; working tree {tree}"]
    if named and b.differs:
        shown = ", ".join(b.differs[:WARN_NAMES])
        more = f" (+{n - WARN_NAMES} more)" if n > WARN_NAMES else ""
        out.append(f"# warning: changed since this map: {shown}{more}")
    return out


def call_line(c: CallSite) -> str:
    """`- path:line: source line`, cut to LINE_CAP around the name so the name stays."""
    text = c.text
    if len(text) > LINE_CAP:
        i = max(text.find(c.name), 0)
        if i + len(c.name) <= LINE_CAP - 3:
            text = text[: LINE_CAP - 3] + "..."
        else:
            text = "..." + text[i: i + LINE_CAP - 6] + "..."
    return f"- {c.path}:{c.line}: {text}"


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


def _call_sites(repo: Path, base: str, fps: Sequence[str], paths: Sequence[str],
                sources) -> list[CallSite]:
    """_call_sites_of, kept by blob ids (card 1582): the --for files at base and every code
    file at the pack's SHA are named by blob, so a stored answer reads no file."""
    from rco.core.sources import Sources, code_hash, paths_key
    from rco.core.views import ContractReader
    if not isinstance(sources, Sources):
        return _call_sites_of(repo, base, fps, paths, sources)
    base_blobs = {e.path: e.blob for e in gitread.ls_tree(repo, base) if e.path in set(fps)}
    got = sources.reader.like(ContractReader).cached(
        "call_sites", [sorted(fps), sorted(base_blobs.items()), paths_key(paths), sources.key()],
        lambda: [[c.path, c.line, c.name, c.text] for c in _call_sites_of(repo, base, fps, paths, sources)],
        code=(__name__, "rco.core.contract"))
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
    have = [p for p in fps if p in base_ents]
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



_WORD = re.compile(r"[a-zA-Z_$][\w$]*")


def names_in(code, paths: Iterable[str]) -> set[str]:
    """The identifiers the --for files name, plus the original name of every `x as y`
    alias whose alias `y` they name (`rco map --for` outlines only these).

    Read through ForNamesReader, which keeps the names by blob id: a warm run reads no
    --for blob again (card 1582)."""
    from rco.core.views import ForNamesReader
    paths = [p for p in paths if p in code]
    got = code.reader.like(ForNamesReader).get(code, paths) if paths else {}
    words: set[str] = set()
    aliases: list[tuple[str, str]] = []
    for ids, pairs in got.values():
        words.update(ids)
        aliases += [(a, b) for a, b in pairs]
    for _ in range(len(aliases) + 1):
        new = {a for a, b in aliases if b in words} - words
        if not new:
            break
        words |= new
    return words


def _export_slice(n: Node, names: set[str]) -> Node | None:
    """An export list cut to the names the --for files name; None when none is."""
    import json
    try:
        xs = json.loads(n.sig)
    except ValueError:
        xs = None
    if not isinstance(xs, list):
        return n
    kept = [x for x in xs if isinstance(x, str) and x in names]
    if not kept:
        return None
    return replace(n, sig=json.dumps(kept)) if len(kept) < len(xs) else n


def _slice_symbol(n: Node, names: set[str]) -> Node | None:
    """A symbol of an imported file when the --for files name it, else None. A container
    (class, table, ...) none of whose own name is named stays only for the members that are."""
    if n.kind is Kind.EXPORT:
        return _export_slice(n, names)
    if n.name in names or n.name.lstrip("-") in names:
        return n
    if n.kind in (Kind.FUNCTION, Kind.METHOD, Kind.FIELD, Kind.CONSTANT, Kind.FLAG,
                  Kind.COLUMN, Kind.INDEX) or not n.children:
        return None
    kids = tuple(k for k in (_slice_symbol(c, names) for c in n.children) if k is not None)
    return replace(n, children=kids) if kids else None


def slice_imported(trees: Sequence[Tree], names: set[str]) -> list[Tree]:
    """The imported files' outlines cut to the symbols the --for files name.

    A file none of whose symbols is named keeps its whole outline (the --for files can
    use it through a namespace, a side effect or selectors).
    """
    out: list[Tree] = []
    for t in trees:
        nodes: list[Node] = []
        for top in t.nodes:
            if top.kind in CONTAINERS:
                kids = tuple(k for k in (_slice_symbol(c, names) for c in top.children) if k is not None)
                nodes.append(replace(top, children=kids))
            elif top.kind is Kind.COMMAND:
                words = set(_WORD.findall(top.name))
                if words & names or any(c.name.lstrip("-") in names or c.name in names
                                        for c in top.children):
                    nodes.append(top)
            else:
                k = _slice_symbol(top, names)
                if k is not None:
                    nodes.append(k)
        if nodes and not any(n.children or n.kind not in CONTAINERS for n in nodes) \
                and any(n.children for n in t.nodes):
            # the --for files name none of this file's symbols (a side-effect import, a
            # stylesheet, a namespace import): keep its whole outline
            nodes = list(t.nodes)
        if nodes:
            out.append(replace(t, nodes=tuple(nodes)))
    return out


def pack_markdown(p: Pack, for_label: str = "") -> str:
    """The same object as markdown (`rco map --format markdown`); nothing is counted here."""
    noop = next((n for n in NOOP_NOTES if n in p.notes), None)
    if noop:
        # card 1341: one short body line; a staleness warning or the
        # "working tree included" names line still follows when it applies
        extra = [x for x in built_lines(p)
                 if x.startswith("# warning:") or x.startswith("# working tree included:")]
        return "\n".join([f"# rco map  (SHA={p.sha[:7]}): {noop}", *extra, *_part_lines(p)]) + "\n"
    flagged = _name_flags(p.notes)
    out = [f"# rco map  (SHA={p.sha[:7]})"]
    out += built_lines(p, named=bool(p.trees) or bool(for_label))
    out += ["", "## Forest"]
    out += [forest_line(e, flagged.get(e.id, "")) for e in p.forest]
    if p.trees:
        out += ["", f"## Trees (files imported by --for {for_label}; the --for files are under Own files)"
                if for_label else "## Trees"]
        prev = None
        for t in p.trees:
            if t.module != prev:
                out.append(f"### {t.module}")
                prev = t.module
            for n in t.nodes:
                out += _tree_lines(n)
    if p.calls:
        out += ["", "## Call sites (changed public names of the --for files, "
                "first use in each file that imports them)"]
        out += [call_line(c) for c in p.calls]
    out += _part_lines(p)
    return "\n".join(out) + "\n"


def _part_lines(p: Pack) -> list[str]:
    """The --for files' parts (card 1390): what changed against base, then the outline."""
    if not p.parts:
        return []
    out = ["", "## Own files (`parts`: the --for files' nodes; look these up instead of reading the file)"]
    for f in p.parts:
        if f.changed is None:
            out.append(f"### {f.path}  (no base: the outline)")
        else:
            out.append(f"### {f.path}  (against {f.base[:7]}: "
                       f"changed {', '.join('.'.join(k) for k in f.changed) or 'none'}"
                       + (f"; removed {', '.join('.'.join(k) for k in f.removed)}" if f.removed else "")
                       + ")")
        for n in f.nodes:
            out += _tree_lines(n)
    return out


def map_json(p: Pack) -> bytes:
    """The bytes `rco map` emits as JSON (the default format)."""
    return canon.canonical_json(pack_to_obj(p)) + b"\n"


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
        trees = slice_imported(trees, names_in(code, fps))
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
