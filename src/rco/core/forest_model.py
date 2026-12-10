"""Frozen Phase 2 data model (docs/design/forest-contract.md, sections 2 to 4).

Changing a type here is a step-0 follow-up; every open Phase 2 step hears first.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from rco.core import mapjson, textio
from rco.core.canon import canonical_json, sha256_tag
from rco.core.model import Node, Tree

SCHEMA_FOREST = "rco.forest/1"
SCHEMA_FORESTHASH = "rco.foresthash/1"
SCHEMA_PACK = "rco.agentmap/2"  # rco map (card 1388); rco.map/1 stays the full Map of rco tree
# /2: lines, inherited module, hash, one extractors list (core/mapjson.py)
SCHEMA_UPDATE = "rco.update/1"

# Mined prose has no model; its fingerprint uses these fixed values.
MINED_PROMPT_VERSION = "mined/1"
MINED_MODEL_ID = ""
PROSE_CAP = 300  # characters, every prose source
DEFAULT_POINTER = "main"

_FOREST_KEYS = frozenset({"schema", "sha", "notes", "modules"})
_ENTRY_KEYS = frozenset({"id", "layer", "depends_on", "used_by", "entry_points",
                         "owns", "tree_hash", "prose"})
_OWNS_KEYS = frozenset({"commands", "tables", "routes"})
_PROSE_KEYS = frozenset({"text", "source", "tree_hash", "prompt_version", "model_id"})
_PACK_KEYS = frozenset({"schema", "sha", "used", "forest", "extractors", "trees", "stale",
                        "notes", "built", "calls", "parts"})
_PART_KEYS = frozenset({"path", "base", "nodes", "changed", "removed"})
_CALL_KEYS = frozenset({"path", "line", "name", "text"})
_BUILT_KEYS = frozenset({"source", "head", "behind", "differs"})


class ProseSource(str, Enum):
    MINED = "mined"
    DERIVED = "derived"  # computed from Tree facts when nothing can be mined
    LLM = "llm"


@dataclass(frozen=True, slots=True)
class Owns:
    """Names a module owns, read from its Tree. Each tuple is sorted, unique."""

    commands: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()
    routes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Prose:
    """Optional prose for one module, written for exactly one TreeHash."""

    text: str
    source: ProseSource
    tree_hash: str
    prompt_version: str = MINED_PROMPT_VERSION
    model_id: str = MINED_MODEL_ID


@dataclass(frozen=True, slots=True)
class ForestEntry:
    """One module in the Forest. Everything but prose is computed from git."""

    id: str
    layer: int
    depends_on: tuple[str, ...]
    used_by: tuple[str, ...]
    entry_points: tuple[str, ...]
    owns: Owns
    tree_hash: str
    prose: Prose | None = None


@dataclass(frozen=True, slots=True)
class Forest:
    sha: str
    entries: tuple[ForestEntry, ...]  # sorted by id
    notes: tuple[str, ...] = ()  # sorted; cycles and skipped edges land here


@dataclass(frozen=True, slots=True)
class CallSite:
    """The first use of a changed public name of a --for file in a file that imports it (card 1360)."""

    path: str  # the importer
    line: int  # 1-based
    name: str  # the changed public name, as rco.core.contract.changed_names gives it
    text: str  # that source line, stripped


@dataclass(frozen=True, slots=True)
class BuiltFrom:
    """Where a pack came from, computed when it was built (card 1315).

    source is "store", "git", or "worktree" (a pack built from a worktree
    snapshot of the current HEAD); head is HEAD at build time (None without a
    commit); behind counts commits from the pack's SHA to HEAD (None when the
    SHA is not on HEAD's history); differs lists working-tree paths that
    differ from the named commit (tracked changes plus untracked files). When
    source is "worktree" those paths are already in the pack, not a warning.
    """

    source: str
    head: str | None
    behind: int | None
    differs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FilePart:
    """A --for file's parts in the map (card 1390): its outlined nodes, not its text.

    changed and removed name nodes by their names from the file's top node
    down (["pkg.b", "Job", "run"]); a node is changed when its object (kind,
    name, sig, doc, attrs, not its children) differs from base or it is new.
    changed is None when there is no base. A body-only edit changes no node.
    """

    path: str
    base: str | None
    nodes: tuple[Node, ...]
    changed: tuple[tuple[str, ...], ...] | None = None
    removed: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class Pack:
    sha: str
    used: int  # estimated tokens of the JSON `rco map` emits (card 1388)
    forest: tuple[ForestEntry, ...]
    trees: tuple[Tree, ...]  # with --for: one Tree per imported file, nearest first (card 1340)
    stale: tuple[str, ...]  # module ids whose prose TreeHash != current TreeHash
    notes: tuple[str, ...] = ()
    built: BuiltFrom | None = None
    calls: tuple[CallSite, ...] = ()  # with --for and a base: call sites in importers (card 1360)
    parts: tuple[FilePart, ...] = ()  # with --for: the --for files' parts (card 1390)


@dataclass(frozen=True, slots=True)
class UpdateResult:
    """What one `rco map --preload` did. A refused swap is not an error (exit 0)."""

    name: str  # pointer name
    old: str | None  # pointer value read at start
    new: str
    swapped: bool
    extracted: tuple[str, ...]  # module ids whose Tree was written this run
    queued: tuple[str, ...]  # module ids queued for prose, only when swapped
    notes: tuple[str, ...] = ()


def is_stale(prose: Prose | None, current_tree_hash: str) -> bool:
    """README rule 3: staleness is computed at read time, never stored."""
    return prose is not None and prose.tree_hash != current_tree_hash


def forest_hash(tree_hash: str, edges: tuple[str, ...], prompt_version: str = MINED_PROMPT_VERSION,
                model_id: str = MINED_MODEL_ID) -> str:
    """ForestHash = sha256 of canonical {tree_hash, edges, prompt_version, model_id}."""
    return sha256_tag(canonical_json({
        "schema": SCHEMA_FORESTHASH,
        "tree_hash": tree_hash,
        "edges": sorted(set(edges)),
        "prompt_version": prompt_version,
        "model_id": model_id,
    }))


# tiktoken encoding, or None after a failed import; _enc_failed stays set
# for the process so pack does not retry a missing extra on every call
_enc = None
_enc_failed = False


def estimate_tokens(text: str) -> int:
    """Tokens of map text (card 1343): o200k_base when tiktoken is installed,
    otherwise characters / 3.5, rounded up (a conservative stand-in)."""
    global _enc, _enc_failed
    if _enc is None and not _enc_failed:
        try:
            import tiktoken
            _enc = tiktoken.get_encoding("o200k_base")
        except Exception:
            _enc_failed = True
    method = "tiktoken o200k_base" if _enc is not None else "characters / 3.5"
    from rco.store.facts import active as facts_active, cached_layer, layer_key
    store = facts_active()
    key = None
    if store is not None:
        import hashlib
        key = layer_key("tokens", method, hashlib.sha256(textio.key_bytes(text)).hexdigest())
        hit = store.get_layer("tokens", key)
        if hit is not None:
            import json
            return int(json.loads(bytes(hit)))
    n = len(_enc.encode(text, disallowed_special=())) if _enc is not None else (
        (len(text) * 2 + 6) // 7 if text else 0)
    if store is not None and key is not None:
        from rco.store import StoreConflict
        from rco.core.canon import canonical_json
        try:
            store.put_layer("tokens", key, canonical_json(n))
        except StoreConflict:
            hit = store.get_layer("tokens", key)
            if hit is not None:
                import json
                return int(json.loads(bytes(hit)))
    return n


def token_method() -> str:
    """How estimate_tokens is counting, after the same one-time probe."""
    estimate_tokens("")
    return "tiktoken o200k_base" if _enc is not None else "characters / 3.5"


# ---- canonical JSON ----------------------------------------------------------

def _strict(o: object, allowed: frozenset[str], what: str) -> dict:
    if not isinstance(o, dict):
        raise ValueError(f"{what}: expected an object")
    extra = set(o) - allowed
    if extra:
        raise ValueError(f"{what}: unknown keys {sorted(extra)}")
    return o


def _exact(o: object, keys: frozenset[str], what: str) -> dict:
    """Every key, no more: an older shape is an error, not a default."""
    o = _strict(o, keys, what)
    missing = keys - set(o)
    if missing:
        raise ValueError(f"{what}: missing keys {sorted(missing)}")
    return o


def _names(xs) -> tuple[str, ...]:
    return tuple(sorted({str(x) for x in xs}))


def prose_to_obj(p: Prose) -> dict:
    return {"text": p.text, "source": p.source.value, "tree_hash": p.tree_hash,
            "prompt_version": p.prompt_version, "model_id": p.model_id}


def prose_from_obj(o: object) -> Prose:
    o = _strict(o, _PROSE_KEYS, "prose")
    return Prose(str(o["text"]), ProseSource(o["source"]), str(o["tree_hash"]),
                 str(o.get("prompt_version", MINED_PROMPT_VERSION)),
                 str(o.get("model_id", MINED_MODEL_ID)))


def entry_to_obj(e: ForestEntry) -> dict:
    o: dict = {
        "id": e.id,
        "layer": e.layer,
        "depends_on": list(e.depends_on),
        "used_by": list(e.used_by),
        "entry_points": list(e.entry_points),
        "owns": {"commands": list(e.owns.commands), "tables": list(e.owns.tables),
                 "routes": list(e.owns.routes)},
        "tree_hash": e.tree_hash,
    }
    if e.prose is not None:
        o["prose"] = prose_to_obj(e.prose)
    return o


def entry_from_obj(o: object) -> ForestEntry:
    o = _strict(o, _ENTRY_KEYS, "forest entry")
    ow = _strict(o.get("owns", {}), _OWNS_KEYS, "owns")
    layer = o["layer"]
    if not isinstance(layer, int) or isinstance(layer, bool) or layer < 0:
        raise ValueError("forest entry: layer must be an int >= 0")
    return ForestEntry(
        id=str(o["id"]),
        layer=layer,
        depends_on=_names(o.get("depends_on", [])),
        used_by=_names(o.get("used_by", [])),
        entry_points=_names(o.get("entry_points", [])),
        owns=Owns(_names(ow.get("commands", [])), _names(ow.get("tables", [])),
                  _names(ow.get("routes", []))),
        tree_hash=str(o["tree_hash"]),
        prose=prose_from_obj(o["prose"]) if o.get("prose") is not None else None,
    )


def forest_to_obj(f: Forest) -> dict:
    return {"schema": SCHEMA_FOREST, "sha": f.sha, "notes": list(f.notes),
            "modules": [entry_to_obj(e) for e in sorted(f.entries, key=lambda e: e.id)]}


def forest_from_obj(o: object) -> Forest:
    o = _strict(o, _FOREST_KEYS, "forest")
    if o.get("schema") != SCHEMA_FOREST:
        raise ValueError(f"forest: schema must be {SCHEMA_FOREST}")
    entries = tuple(sorted((entry_from_obj(e) for e in o["modules"]), key=lambda e: e.id))
    return Forest(str(o["sha"]), entries, tuple(sorted(str(n) for n in o.get("notes", []))))


def _map_entry(e: ForestEntry) -> dict:
    """A forest entry as the map writes it: the TreeHash is `hash`, in the prose too."""
    o = entry_to_obj(e)
    o["hash"] = o.pop("tree_hash")
    if "prose" in o:
        o["prose"]["hash"] = o["prose"].pop("tree_hash")
    return o


def _entry_from_map(o: object) -> ForestEntry:
    o = dict(_strict(o, _ENTRY_KEYS - {"tree_hash"} | {"hash"}, "forest entry"))
    if "hash" in o:
        o["tree_hash"] = o.pop("hash")
    if isinstance(o.get("prose"), dict):
        o["prose"] = dict(o["prose"])
        if "hash" in o["prose"]:
            o["prose"]["tree_hash"] = o["prose"].pop("hash")
    return entry_from_obj(o)


def pack_to_obj(p: Pack) -> dict:
    exts = mapjson.common_extractors(p.trees)
    return {
        "schema": SCHEMA_PACK,
        "sha": p.sha,
        "used": p.used,
        "forest": [_map_entry(e) for e in p.forest],
        "extractors": [list(e) for e in exts],
        "trees": [mapjson.tree_to_obj(t, exts) for t in p.trees],
        "stale": list(p.stale),
        "notes": list(p.notes),
        "built": None if p.built is None else {
            "source": p.built.source, "head": p.built.head,
            "behind": p.built.behind, "differs": list(p.built.differs)},
        "calls": [{"path": c.path, "line": c.line, "name": c.name, "text": c.text}
                  for c in p.calls],
        "parts": [{"path": f.path, "base": f.base,
                   "nodes": [mapjson.node_to_obj(n) for n in f.nodes],
                   "changed": None if f.changed is None else [list(c) for c in f.changed],
                   "removed": [list(r) for r in f.removed]} for f in p.parts],
    }


def pack_from_obj(o: object) -> Pack:
    o = _exact(o, _PACK_KEYS, "pack")
    if o.get("schema") != SCHEMA_PACK:
        raise ValueError(f"pack: schema must be {SCHEMA_PACK}")
    exts = tuple((str(a), str(b)) for a, b in o["extractors"])
    return Pack(
        sha=str(o["sha"]), used=int(o["used"]),
        forest=tuple(_entry_from_map(e) for e in o["forest"]),
        trees=tuple(mapjson.tree_from_obj(t, exts) for t in o["trees"]),
        stale=tuple(str(x) for x in o["stale"]),
        notes=tuple(str(x) for x in o["notes"]),
        built=_built_from_obj(o["built"]),
        calls=tuple(_call_from_obj(c) for c in o["calls"]),
        parts=tuple(_part_from_obj(f) for f in o["parts"]),
    )


def _part_from_obj(o: object) -> FilePart:
    o = _exact(o, _PART_KEYS, "pack part")
    ch = o["changed"]
    return FilePart(path=str(o["path"]), base=None if o["base"] is None else str(o["base"]),
                    nodes=tuple(mapjson.node_from_obj(n) for n in o["nodes"]),
                    changed=None if ch is None else tuple(tuple(str(x) for x in c) for c in ch),
                    removed=tuple(tuple(str(x) for x in r) for r in o["removed"]))


def _call_from_obj(o: object) -> CallSite:
    o = _strict(o, _CALL_KEYS, "pack call")
    return CallSite(path=str(o["path"]), line=int(o["line"]), name=str(o["name"]),
                    text=str(o["text"]))


def _built_from_obj(o: object) -> BuiltFrom | None:
    if o is None:
        return None
    o = _strict(o, _BUILT_KEYS, "pack built")
    head, behind = o.get("head"), o.get("behind")
    return BuiltFrom(source=str(o["source"]), head=None if head is None else str(head),
                 behind=None if behind is None else int(behind),
                 differs=tuple(str(x) for x in o.get("differs", [])))
