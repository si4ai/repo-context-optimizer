"""shadow mode, stage 1, for rco concepts.

Two hooks log a bundled rco_concepts model beside the live result:

- ConceptScorer.score (library): rco_concepts v0001 (bge-base-en-v1.5 embeddings
  plus a linear logistic head), one JSON line per item.
- rco map --for (CLI): with --classifier-mode shadow, or
  RCO_CONCEPTS_CLASSIFIER_MODE=shadow, one JSON line for the --for query and one
  per candidate file of the map.

Each line holds:

  {"input_hash", "status_quo_decision", "classifier_pred", "confidence",
   "latency_ms", "gray_labels", "overlay_added", "agree", "kind", "model"}

The live results, stdout and exit code never change. A shadow failure (encoder
not installed or not cached, unreadable model, unwritable log) prints one
stderr note and leaves the result as is. The default mode is shadow (pass --classifier-mode off or RCO_CONCEPTS_CLASSIFIER_MODE=off to opt out).

No duplicate reads: the library hook scores the adapter text of each item. When
the scorer has a signal adapter, its text is rendered through that adapter,
whose cache already holds every blob the live scoring read. When it has none,
only text the item already carries is used, and an item without rendered text
is logged as "unscored" instead of reading its files again. The map hook runs
inside the same per-run memo scope as the map build, so a blob the map read is
served from that cache, and each blob is read from git at most once per run.

The map hook uses the cycle 10 CPU blend (v0002), which needs only the standard
library and decides with band 0.30 to 0.35, gray labels accepted. Its rows also
carry cycle_id. An explicit RCO_CONCEPTS_SHADOW_MODEL may name a cycle 10 bundle
or a legacy v0001-layout bundle.

Precision vs recall: the library model decides with its recall profile (band 0.35 to
0.55, gray labels accepted), so it prefers an extra candidate over a missed
concept, the same recall bias as the live rco [concepts] default.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Any, Sequence

from rco.core import textio

MODES = ("off", "shadow")
DEFAULT_LOG = ".rco/shadow/rco_concepts.jsonl"
ENV_MODE = "RCO_CONCEPTS_CLASSIFIER_MODE"
ENV_MODEL = "RCO_CONCEPTS_SHADOW_MODEL"
ENV_LOG = "RCO_CONCEPTS_SHADOW_LOG"
FIELDS = ("input_hash", "status_quo_decision", "classifier_pred", "confidence", "latency_ms")
_RENDERED = ("id=", "paths=", "langs=", "symbols=", "edges=", "externals=", "shape=")
_skip_noted = False


def resolve_mode(mode: str | None) -> str:
    if mode is None:
        mode = os.environ.get(ENV_MODE) or "shadow"
    if mode not in MODES:
        raise ValueError(f"concepts shadow mode is off or shadow, not {mode!r}")
    return mode


def input_hash(item_id: str, text: str) -> str:
    h = hashlib.sha256()
    h.update(textio.key_bytes("rco-concepts-shadow/v1:" + item_id + "\0"))
    h.update(textio.key_bytes(text))
    return h.hexdigest()


def _carried_text(item: Any) -> str | None:
    text = getattr(item, "text", "")
    if isinstance(text, str) and text.startswith(_RENDERED):
        return text
    return None


def shadow_texts(items: Sequence[Any], adapter: Any | None) -> list[str | None]:
    """Adapter text per item without a second blob read; None when it is not available."""
    out: list[str | None] = []
    for it in items:
        carried = _carried_text(it)
        if carried is not None:
            out.append(carried)
        elif adapter is not None:
            out.append(adapter.to_text(it))
        else:
            out.append(None)
    return out


def _model_name(model: Any) -> str:
    return f"rco_concepts/{model.version}" if model.version else "rco_concepts"


def _row(item_id: str, text: str | None, status_quo: Any, scored: Any, t0: float,
         kind: str, model_name: str, extra: dict | None = None) -> dict:
    latency = round((time.perf_counter() - t0) * 1000.0, 3)
    if text is None or scored is None:
        row = {
            "input_hash": input_hash(item_id, ""),
            "status_quo_decision": status_quo,
            "classifier_pred": "unscored",
            "confidence": None,
            "latency_ms": latency,
            "gray_labels": [],
            "overlay_added": False,
            "agree": None,
        }
    else:
        pred = list(scored.accepted)
        conf = max((scored.scores[l] for l in pred if l in scored.scores), default=0.0)
        row = {
            "input_hash": input_hash(item_id, text),
            "status_quo_decision": status_quo,
            "classifier_pred": pred,
            "confidence": round(conf, 6),
            "latency_ms": latency,
            "gray_labels": list(scored.gray),
            "overlay_added": False,
            "agree": pred == status_quo if isinstance(status_quo, list) else None,
        }
    row["kind"] = kind
    row["model"] = model_name
    if extra:
        row.update(extra)
    return row


def shadow_rows(items: Sequence[Any], results: Sequence[Any], adapter: Any | None,
                model_dir: str | None, embedder: Any | None = None) -> list[dict]:
    from rco.models import rco_concepts as M

    t0 = time.perf_counter()
    model = M.load_model(model_dir if model_dir else None)
    texts = shadow_texts(items, adapter)
    scored_texts = [t for t in texts if t is not None]
    scored = iter(M.score_texts(model, scored_texts, embedder) if scored_texts else [])
    by_id = {str(getattr(r, "item_id", "")): r for r in results}
    rows: list[dict] = []
    for idx, it in enumerate(items):
        item_id = str(getattr(it, "id", ""))
        live = by_id.get(item_id)
        if live is None and idx < len(results):
            live = results[idx]
        status_quo = sorted(str(x) for x in (getattr(live, "accepted_labels", ()) or ()))
        text = texts[idx]
        rows.append(_row(item_id, text, status_quo, next(scored) if text is not None else None,
                         t0, "item", _model_name(model)))
    return rows


def log_path(given: str | Path | None, repo: Path | None = None) -> Path:
    if given:
        p = Path(given)
        return p if p.is_absolute() else Path.cwd() / p
    env = os.environ.get(ENV_LOG)
    if env:
        p = Path(env)
        return p if p.is_absolute() else Path.cwd() / p
    if repo is not None and (repo / ".rco").is_dir():
        return repo / DEFAULT_LOG
    if repo is None and (Path.cwd() / ".rco").is_dir():
        return Path.cwd() / DEFAULT_LOG
    from rco.store import facts
    return facts.default_path().parent / "shadow" / "rco_concepts.jsonl"


def _append(path: Path, rows: Sequence[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(textio.json_text(r, sort_keys=True) + "\n" for r in rows)
    textio.Output.write_file(path, text, append=True)


def record_shadow(items: Sequence[Any], results: Sequence[Any], adapter: Any | None,
                  model_dir: str | None, given_log: str | Path | None) -> None:
    """Append one shadow row per item; never raises, never changes the results."""
    try:
        rows = shadow_rows(items, results, adapter, model_dir)
        _append(log_path(given_log), rows)
    except Exception as e:  # shadow must never change the live result
        global _skip_noted
        if not _skip_noted:
            _skip_noted = True
            textio.Output.stderr(f"rco concepts: shadow classifier skipped ({type(e).__name__}: {e}); "
                                 "the live concept result is unchanged")


# --- rco map --for -------------------------------------------------------------


def map_candidates(pack: Any, for_paths: Sequence[str], all_paths: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    """(--for paths that are files at the commit, candidate files, files the live map outlined).

    Candidates are the files the live map outlines for --for: the imported files
    in its Trees and the --for files' own parts. When the live map outlines no
    file (for example a --for task text that names no path), every code file of
    the commit is a candidate, so the shadow log still compares the query with
    the repo.
    """
    known = set(all_paths)
    fors = sorted({p.replace("\\", "/") for p in for_paths if p.replace("\\", "/") in known})
    outlined: set[str] = set()
    for tree in getattr(pack, "trees", ()) or ():
        outlined.update(n.path for n in tree.nodes if getattr(n, "path", ""))
    for part in getattr(pack, "parts", ()) or ():
        p = getattr(part, "path", "")
        if p:
            outlined.add(p)
    outlined &= known
    if not outlined:
        return fors, sorted(known), []
    return fors, sorted(outlined | set(fors)), sorted(outlined)


def map_shadow_rows(repo: Path, sha: str, for_paths: Sequence[str], pack: Any,
                    embedder: Any | None = None) -> list[dict]:
    from rco.concepts.items import items_from_paths
    from rco.concepts.signals import RcoSignalAdapter
    from rco.core import forest
    from rco.models import rco_concepts as M

    t0 = time.perf_counter()
    from rco.models.rco_concepts import cycle10

    if embedder is not None:
        model = M.load_model(None)
    else:
        model = cycle10.load_map_model()
    sources = forest.read_sources(repo, sha)
    all_paths = sorted(sources.keys())
    fors, candidates, live_selected = map_candidates(pack, for_paths, all_paths)
    adapter = RcoSignalAdapter(sources, paths=all_paths)
    items = {it.id: it for it in items_from_paths(candidates)}
    texts = [adapter.to_text(items[p]) for p in candidates]
    query = " ".join(for_paths)
    extra: dict = {}
    if isinstance(model, cycle10.Cycle10Model):
        signals = adapter.extract_signals([items[p] for p in candidates])
        metadata: list[dict | None] = [None] + [
            {"kind": items[p].kind, "signals": sig} for p, sig in zip(candidates, signals)
        ]
        scored = cycle10.score_map(model, [query, *texts], metadata)
        extra = {"cycle_id": model.cycle_id}
    else:
        scored = M.score_texts(model, [query, *texts], embedder)
    q_score, f_scores = scored[0], scored[1:]
    q_labels = set(q_score.accepted)
    name = _model_name(model)
    rows = [_row("map-for:" + query, query, live_selected, q_score, t0, "query", name,
                 {"query": query, "sha": sha, **extra})]
    for path, text, s in zip(candidates, texts, f_scores):
        overlap = sorted(q_labels & set(s.accepted))
        status = "selected" if path in live_selected else "not_selected"
        rows.append(_row("map-file:" + path, text, status, s, t0, "file", name,
                         {"path": path, "query": query, "sha": sha, "overlap": overlap,
                          "concept_match": bool(overlap), "for_path": path in fors, **extra}))
    return rows


def record_map_shadow(repo: Path, sha: str | None, for_paths: Sequence[str] | None, pack: Any,
                      given_log: str | None, embedder: Any | None = None) -> None:
    """Append the rco map --for shadow rows; never raises, never touches the map."""
    try:
        if not for_paths or sha is None:
            return
        rows = map_shadow_rows(repo, sha, list(for_paths), pack, embedder)
        _append(log_path(given_log, repo), rows)
    except Exception as e:  # shadow must never change the live map
        textio.Output.stderr(f"rco map: shadow classifier skipped ({type(e).__name__}: {e}); "
                             "the live map is unchanged")


def map_pack_with_shadow(repo: Path, args: Any, store_for: Any, on_live: Any) -> tuple[str | None, Any]:
    """The rco map pack, with rco_concepts shadow rows logged after it when shadow mode is on.

    The build and the shadow scoring share one memo scope, so a blob the map read
    is served from the run cache and never read from git twice. Returns
    (resolved sha, pack), the same pair the plain map path computes.
    """
    from rco.commands.common import resolve_sha
    from rco.core import memo, pack
    from rco.core.output import UsageError

    try:
        mode = resolve_mode(getattr(args, "classifier_mode", None))
    except ValueError as e:
        raise UsageError(str(e)) from e
    given_log = getattr(args, "shadow_log", None)
    if given_log and mode != "shadow":
        raise UsageError("--shadow-log needs --classifier-mode shadow")
    with memo.scope():
        sha = resolve_sha(repo, args.sha)
        if sha is None:
            p = pack.empty_pack()
        else:
            p = pack.live_pack(repo, sha, args.for_paths, store_for(repo, sha), on_live)
        if mode == "shadow" and args.for_paths:
            record_map_shadow(repo, p.sha if sha is not None else None, args.for_paths, p, given_log)
    return sha, p
