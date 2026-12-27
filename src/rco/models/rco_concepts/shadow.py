"""shadow mode, stage 1, for rco concepts.

rco.concepts is library-only: no rco command calls it, so the shadow hook sits
on ConceptScorer.score. The live ConceptScorer result stays the only decision.
When shadow mode is on, the external rco_concepts candidate (champion
ucb-t000-5389f1 plus the cs.ml taxonomy-prior overlay) scores the same items,
and one JSON line per item is appended to the shadow log:

  {"input_hash", "status_quo_decision", "classifier_pred", "confidence",
   "latency_ms", "gray_labels", "overlay_added", "agree"}

The returned ConceptResult tuple never changes. A shadow failure (no model
directory, unreadable or corrupt model, unwritable log) prints one stderr note
and leaves the result as is.

No duplicate reads: the shadow scores the adapter text of each item. When the
scorer has a signal adapter, its text is rendered through that adapter, whose
cache already holds every blob the live scoring read. When it has none, only
text the item already carries is used, and an item without rendered text is
logged as "unscored" instead of reading its files again.

Precision vs recall: the candidate decides with its recall profile (band 0.55
to 0.75, gray labels accepted), so it prefers an extra candidate over a missed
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


def resolve_mode(mode: str | None) -> str:
    if mode is None:
        mode = os.environ.get(ENV_MODE) or "off"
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


def shadow_rows(items: Sequence[Any], results: Sequence[Any], adapter: Any | None,
                model_dir: str | None) -> list[dict]:
    from rco.models import rco_concepts as M

    t0 = time.perf_counter()
    model = M.load_model(model_dir if model_dir else os.environ.get(ENV_MODEL))
    texts = shadow_texts(items, adapter)
    by_id = {str(getattr(r, "item_id", "")): r for r in results}
    rows: list[dict] = []
    for idx, it in enumerate(items):
        item_id = str(getattr(it, "id", ""))
        live = by_id.get(item_id)
        if live is None and idx < len(results):
            live = results[idx]
        status_quo = sorted(str(x) for x in (getattr(live, "accepted_labels", ()) or ()))
        text = texts[idx]
        if text is None:
            rows.append({
                "input_hash": input_hash(item_id, ""),
                "status_quo_decision": status_quo,
                "classifier_pred": "unscored",
                "confidence": None,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                "gray_labels": [],
                "overlay_added": False,
                "agree": None,
            })
            continue
        scored = M.score_text(model, text)
        pred = list(scored.accepted)
        conf = max((scored.scores[l] for l in pred if l in scored.scores), default=0.0)
        rows.append({
            "input_hash": input_hash(item_id, text),
            "status_quo_decision": status_quo,
            "classifier_pred": pred,
            "confidence": round(conf, 6),
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "gray_labels": list(scored.gray),
            "overlay_added": scored.overlay_added,
            "agree": pred == status_quo,
        })
    return rows


def log_path(given: str | Path | None) -> Path:
    if given:
        p = Path(given)
        return p if p.is_absolute() else Path.cwd() / p
    env = os.environ.get(ENV_LOG)
    if env:
        p = Path(env)
        return p if p.is_absolute() else Path.cwd() / p
    return Path.cwd() / DEFAULT_LOG


def record_shadow(items: Sequence[Any], results: Sequence[Any], adapter: Any | None,
                  model_dir: str | None, given_log: str | Path | None) -> None:
    """Append one shadow row per item; never raises, never changes the results."""
    try:
        rows = shadow_rows(items, results, adapter, model_dir)
        path = log_path(given_log)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(textio.json_text(r, sort_keys=True) + "\n" for r in rows)
        textio.Output.write_file(path, text, append=True)
    except Exception as e:  # shadow must never change the live result
        textio.Output.stderr(f"rco concepts: shadow classifier skipped ({type(e).__name__}: {e}); "
                             "the live concept result is unchanged")
