#!/usr/bin/env python3
"""A/B test for card 1377 (rco-concept-ab).

One change at a time, simplest first, on a validation split carved
from the official train repos only. Held-out is scored only for the
final pick. Standard library only. No LLM. Seed 0.

  python3 tools/concept_ab.py extract-names --clones CLONES [--dir DIR]
  python3 tools/concept_ab.py run  [--dir DIR] [--features FEATURES] [--names-scores FILE]
  python3 tools/concept_ab.py check [--dir DIR]

Arms, in order, each compared to the best so far on the validation
split (sorted official train repo ids, index % 5 == 4):
  A0  the #124 hyperparameters (L2 1.0, balanced weights, threshold
      picked on the inner train split)
  A1  plus L2 chosen from a fixed grid on the validation split
  A2  plus positive weights inversely proportional to frequency
  A3  plus a per-concept choice of the model or the names baseline,
      whichever wins on the validation split (ties go to names)

A change is kept only if it beats the best so far on validation micro
F1, then macro F1. A losing change is not stacked; later arms still
try on top of the current best. Nothing is dropped. Times are
measured with a fixed repeat count; they are not pinned. Accuracy
numbers, choices and model bytes are pinned by check.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))
import concept_baseline as cb  # noqa: E402
from rco.core import config as rco_config, filters as rco_filters, model_warm  # noqa: E402
from rco.core import output as rco_output  # noqa: E402
import concept_train as ct  # noqa: E402

DEFAULT_DIR = cb.DEFAULT_DIR
FEATURES_NAME = "tfidf-features.json"
NAMES_SCORES_NAME = "ab-names-scores.json"
RUN_NAME = "model-tfidf-lr-ab-run.json"
MODEL_NAME = "model-tfidf-lr-ab.json"
SEED = 0
# val repos: sorted official train ids whose index % 5 == 4
VAL_INDEX_MOD = 5
VAL_INDEX_REM = 4
# rare: at most this many positives on the inner train split
RARE_MAX_TRAIN_POS = 5
L2_GRID = [1.0, 3.0, 10.0, 30.0, 100.0]
NAMES_THRESHOLD = 0.3
PREDICT_REPEATS = 20
# items used to time prediction: the official train split (inner + val)
WEIGHT_BALANCED = "balanced"
WEIGHT_INV_FREQ = "inv_freq"


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def val_repo_ids(train_repo_ids: list[str]) -> list[str]:
    ids = sorted(train_repo_ids)
    return [ids[i] for i in range(len(ids)) if i % VAL_INDEX_MOD == VAL_INDEX_REM]


def official_train_items(features: dict, corpus: dict) -> tuple[list[dict], list[dict], list[str]]:
    sets = ct._set_ids(corpus)
    train_ids = sets["train"]
    val_ids = val_repo_ids(train_ids)
    inner: list[dict] = []
    val: list[dict] = []
    for it in features["items"]:
        if it["repo"] not in train_ids:
            continue
        if it["repo"] in val_ids:
            val.append(it)
        else:
            inner.append(it)
    return inner, val, val_ids


def example_weights(ys: list[int], mode: str) -> tuple[float, float] | None:
    n = len(ys)
    n_pos = sum(ys)
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    if mode == WEIGHT_INV_FREQ:
        # positive weight inversely proportional to frequency; negatives stay 1
        return (n / float(n_pos), 1.0)
    # #124 default: class-balanced
    return (n / (2.0 * n_pos), n / (2.0 * n_neg))


def fit_ovr_weighted(
    xs: list[list[float]],
    ys: list[int],
    l2: float,
    mode: str,
    epochs: int = ct.EPOCHS,
    step: float = ct.LR_STEP,
) -> tuple[list[float], float]:
    n = len(xs)
    d = len(xs[0]) if xs else 0
    w = [0.0] * d
    b = 0.0
    weights = example_weights(ys, mode)
    if weights is None:
        return w, b
    wp, wn = weights
    xs_s = [ct._sparse(x) for x in xs]
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for x, y in zip(xs_s, ys):
            p = ct._sigmoid(ct._dot_sparse(w, x) + b)
            err = (p - y) * (wp if y == 1 else wn)
            for i, xi in x:
                gw[i] += err * xi
            gb += err
        inv_n = 1.0 / n
        for i in range(d):
            w[i] -= step * (gw[i] * inv_n + l2 * w[i])
        b -= step * (gb * inv_n)
    return w, b


def key_of(it: dict) -> tuple[str, str, str]:
    return (it["repo"], it["kind"], it["path"])


def gold_of(items: list[dict]) -> dict[tuple[str, str, str], set[str]]:
    return {key_of(it): set(it["concepts"]) for it in items}


def fit_arm(
    inner: list[dict],
    l2: float,
    weight_mode: str,
    threshold_items: list[dict],
) -> dict:
    """fit on inner items; pick a threshold on threshold_items."""
    vocab, idf = ct.build_vocab(inner)
    vindex = {t: i for i, t in enumerate(vocab)}
    xs = [ct.vectorize(it["tokens"], vindex, idf) for it in inner]
    pos: Counter[str] = Counter()
    for it in inner:
        pos.update(it["concepts"])
    concepts = sorted(pos)
    weights = {}
    bias = {}
    for cid in concepts:
        ys = [1 if cid in it["concepts"] else 0 for it in inner]
        w, b = fit_ovr_weighted(xs, ys, l2, weight_mode)
        weights[cid] = [round(v, 8) for v in w]
        bias[cid] = round(b, 8)
    th_xs = [ct.vectorize(it["tokens"], vindex, idf) for it in threshold_items]
    th_gold = gold_of(threshold_items)
    th_scores = {}
    for it, x in zip(threshold_items, th_xs):
        th_scores[key_of(it)] = {
            cid: ct._sigmoid(ct._dot(weights[cid], x) + bias[cid]) for cid in concepts
        }
    ev_ids = sorted(set(concepts) | {c for g in th_gold.values() for c in g})

    def ev_at(t: float) -> float:
        return cb.evaluate(th_gold, th_scores, t, ev_ids)["micro"]["f1"]

    best_th = max(ct.THRESHOLDS, key=lambda t: (ev_at(t), -t))
    return {
        "version": "1.0.0",
        "algorithm": "tfidf-ovr-lr-ab",
        "seed": SEED,
        "min_df": ct.MIN_DF,
        "max_vocab": ct.MAX_VOCAB,
        "l2": l2,
        "weight_mode": weight_mode,
        "epochs": ct.EPOCHS,
        "lr": ct.LR_STEP,
        "n_inner": len(inner),
        "vocab": vocab,
        "idf": [round(v, 8) for v in idf],
        "concepts": concepts,
        "weights": weights,
        "bias": bias,
        "threshold": best_th,
    }


def predict_items(model: dict, items: list[dict]) -> dict[tuple[str, str, str], dict[str, float]]:
    vindex = {t: i for i, t in enumerate(model["vocab"])}
    idf = model["idf"]
    concepts = model["concepts"]
    weights = model["weights"]
    bias = model["bias"]
    out = {}
    for it in items:
        x = ct.vectorize(it["tokens"], vindex, idf)
        out[key_of(it)] = {
            cid: ct._sigmoid(ct._dot(weights[cid], x) + bias[cid]) for cid in concepts
        }
    return out


def ev_ids_of(gold: dict, concepts: list[str]) -> list[str]:
    ids = set(concepts)
    for g in gold.values():
        ids |= set(g)
    return sorted(ids)


def evaluate_split(gold, scores, threshold, concepts) -> dict:
    return cb.evaluate(gold, scores, threshold, ev_ids_of(gold, concepts))


def group_eval(gold, scores, threshold, group: set[str]) -> dict:
    if not group:
        return {"micro": {"f1": 0.0, "precision": 0.0, "recall": 0.0}, "macro": {"f1": 0.0}}
    g2 = {k: (s & group) for k, s in gold.items()}
    sc2 = {k: {c: v for c, v in (scores.get(k) or {}).items() if c in group} for k in gold}
    return cb.evaluate(g2, sc2, threshold, sorted(group))


def rare_common(inner: list[dict]) -> tuple[set[str], set[str], dict[str, int]]:
    pos: Counter[str] = Counter()
    for it in inner:
        pos.update(it["concepts"])
    rare = {c for c, n in pos.items() if n <= RARE_MAX_TRAIN_POS}
    common = {c for c, n in pos.items() if n > RARE_MAX_TRAIN_POS}
    return rare, common, dict(pos)


def val_metrics(gold, scores, threshold, concepts, rare, common) -> dict:
    ev = evaluate_split(gold, scores, threshold, concepts)
    rare_ev = group_eval(gold, scores, threshold, rare)
    common_ev = group_eval(gold, scores, threshold, common)
    return {
        "micro_f1": ev["micro"]["f1"],
        "macro_f1": ev["macro"]["f1"],
        "micro": ev["micro"],
        "macro": ev["macro"],
        "rare_micro_f1": rare_ev["micro"]["f1"],
        "common_micro_f1": common_ev["micro"]["f1"],
        "rare_macro_f1": rare_ev["macro"]["f1"],
        "common_macro_f1": common_ev["macro"]["f1"],
        "n_rare": len(rare),
        "n_common": len(common),
    }


def beats(challenger: dict, best: dict) -> bool:
    if challenger["micro_f1"] > best["micro_f1"]:
        return True
    if challenger["micro_f1"] == best["micro_f1"] and challenger["macro_f1"] > best["macro_f1"]:
        return True
    return False


def time_predict(model: dict, items: list[dict], repeats: int = PREDICT_REPEATS) -> dict:
    # warm once, then time a fixed number of full passes
    predict_items(model, items)
    t0 = time.perf_counter()
    for _ in range(repeats):
        predict_items(model, items)
    elapsed = time.perf_counter() - t0
    n = max(1, len(items) * repeats)
    ms_per_file = (elapsed / n) * 1000.0
    return {
        "repeats": repeats,
        "n_items": len(items),
        "elapsed_s": round(elapsed, 6),
        "predict_ms_per_file": round(ms_per_file, 6),
        "predict_ms_per_1000": round(ms_per_file * 1000.0, 3),
    }


def model_bytes(model: dict) -> int:
    return len(_dump(model).encode("ascii"))


def extract_names_scores(dirpath: Path, clones: Path) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    repos = {r["id"]: r for r in corpus["repos"]}
    items_out = []
    for rid, lab in sorted(labels.items()):
        clone = clones / rid
        if not (clone / ".git").is_dir():
            raise SystemExit(f"{rid}: no checkout at {clone}")
        scored = cb.score_repo(repos[rid], clone, tax, lab["items"], "names")
        for it in lab["items"]:
            s = scored.get((it["kind"], it["path"])) or {}
            items_out.append({
                "repo": rid,
                "kind": it["kind"],
                "path": it["path"],
                "scores": {k: round(v, 8) for k, v in sorted(s.items())},
            })
    return {
        "version": "1.0.0",
        "config": "names",
        "threshold": NAMES_THRESHOLD,
        "n_items": len(items_out),
        "items": items_out,
    }


def names_score_map(blob: dict) -> dict[tuple[str, str, str], dict[str, float]]:
    out = {}
    for it in blob["items"]:
        out[(it["repo"], it["kind"], it["path"])] = dict(it["scores"])
    return out


def per_concept_f1(ev: dict, cid: str) -> float:
    row = (ev.get("per_concept") or {}).get(cid)
    return (row or {}).get("f1", 0.0)


def hybrid_choice(
    val_gold,
    model_scores,
    model_th,
    names_scores,
    names_th,
    concepts,
    class_thresholds: ClassThresholds = None,
) -> dict[str, str]:
    ev_m = evaluate_split(val_gold, shift_scores_for_classes(model_scores, model_th, class_thresholds), model_th, concepts)
    ev_n = evaluate_split(val_gold, shift_scores_for_classes(names_scores, names_th, class_thresholds), names_th, concepts)
    ids = ev_ids_of(val_gold, concepts)
    choice = {}
    for cid in ids:
        mf = per_concept_f1(ev_m, cid)
        nf = per_concept_f1(ev_n, cid)
        # tie goes to names (the simpler side)
        choice[cid] = "model" if mf > nf else "names"
    return choice


def apply_hybrid(
    model_scores,
    model_th,
    names_scores,
    names_th,
    choice: dict[str, str],
    keys,
    concept_ids: list[str] | None = None,
    class_thresholds: ClassThresholds = None,
) -> dict:
    """binary scores (1 or 0) from the chosen source and its own threshold.

    a concept with no val decision defaults to names.
    """
    ids = list(concept_ids) if concept_ids is not None else list(choice)
    # union in a stable order
    extra = [c for c in sorted(choice) if c not in ids]
    ids = ids + extra
    out = {}
    for k in keys:
        row = {}
        for cid in ids:
            src = choice.get(cid, "names")
            if src == "model":
                v = (model_scores.get(k) or {}).get(cid, 0.0)
                row[cid] = 1.0 if v >= class_threshold(cid, model_th, class_thresholds) else 0.0
            else:
                v = (names_scores.get(k) or {}).get(cid, 0.0)
                row[cid] = 1.0 if v >= class_threshold(cid, names_th, class_thresholds) else 0.0
        out[k] = row
    return out


def arm_record(name: str, metrics: dict, model: dict, train_s: float, timed: dict, kept: bool, extra: dict) -> dict:
    rec = {
        "arm": name,
        "kept": kept,
        "l2": model.get("l2"),
        "weight_mode": model.get("weight_mode"),
        "threshold": model.get("threshold"),
        "model_bytes": model_bytes(model),
        "train_s": round(train_s, 6),
        "predict_ms_per_file": timed["predict_ms_per_file"],
        "predict_ms_per_1000": timed["predict_ms_per_1000"],
        "val": {
            "micro_f1": metrics["micro_f1"],
            "macro_f1": metrics["macro_f1"],
            "rare_micro_f1": metrics["rare_micro_f1"],
            "common_micro_f1": metrics["common_micro_f1"],
            "rare_macro_f1": metrics["rare_macro_f1"],
            "common_macro_f1": metrics["common_macro_f1"],
        },
    }
    rec.update(extra)
    return rec


def run_ab(dirpath: Path, features_path: Path, names_path: Path, timing_items: list[dict] | None = None) -> tuple[dict, dict]:
    tax, corpus, _ = cb.load(dirpath)
    features = json.loads(features_path.read_text(encoding="utf-8"))
    names_blob = json.loads(names_path.read_text(encoding="utf-8"))
    names_map = names_score_map(names_blob)
    inner, val, val_ids = official_train_items(features, corpus)
    if not inner or not val:
        raise SystemExit("empty inner train or val split")
    rare, common, pos_counts = rare_common(inner)
    val_gold = gold_of(val)
    official_train = inner + val
    time_on = timing_items if timing_items is not None else official_train

    def metrics_for(model, scores=None, th=None, concepts=None):
        sc = scores if scores is not None else predict_items(model, val)
        t = model["threshold"] if th is None else th
        cids = concepts if concepts is not None else model["concepts"]
        return val_metrics(val_gold, sc, t, cids, rare, common), sc

    arms: list[dict] = []

    # A0: #124 hyperparameters, trained on inner only, threshold on inner
    t0 = time.perf_counter()
    model_a0 = fit_arm(inner, l2=1.0, weight_mode=WEIGHT_BALANCED, threshold_items=inner)
    train_s0 = time.perf_counter() - t0
    m0, sc0 = metrics_for(model_a0)
    timed0 = time_predict(model_a0, time_on)
    rec0 = arm_record("A0", m0, model_a0, train_s0, timed0, True, {"note": "l2 1.0, balanced weights, threshold on inner train"})
    arms.append(rec0)
    best_name = "A0"
    best_metrics = m0
    best_model = model_a0
    best_scores = sc0

    # A1: plus L2 grid, threshold and L2 picked on val
    t0 = time.perf_counter()
    a1_grid = []
    best_l2_model = None
    best_l2_metrics = None
    best_l2_scores = None
    for l2 in L2_GRID:
        # threshold picked on val (the selection set)
        cand = fit_arm(inner, l2=l2, weight_mode=WEIGHT_BALANCED, threshold_items=val)
        met, sc = metrics_for(cand)
        a1_grid.append({"l2": l2, "threshold": cand["threshold"], "val_micro_f1": met["micro_f1"], "val_macro_f1": met["macro_f1"]})
        if best_l2_metrics is None or beats(met, best_l2_metrics):
            best_l2_model, best_l2_metrics, best_l2_scores = cand, met, sc
    train_s1 = time.perf_counter() - t0
    assert best_l2_model is not None and best_l2_metrics is not None
    timed1 = time_predict(best_l2_model, time_on)
    keep1 = beats(best_l2_metrics, best_metrics)
    rec1 = arm_record("A1", best_l2_metrics, best_l2_model, train_s1, timed1, keep1, {"grid": a1_grid})
    arms.append(rec1)
    if keep1:
        best_name, best_metrics, best_model, best_scores = "A1", best_l2_metrics, best_l2_model, best_l2_scores

    # A2: plus inverse-frequency weights, on top of the current best L2
    t0 = time.perf_counter()
    model_a2 = fit_arm(
        inner,
        l2=best_model["l2"],
        weight_mode=WEIGHT_INV_FREQ,
        threshold_items=val,
    )
    train_s2 = time.perf_counter() - t0
    m2, sc2 = metrics_for(model_a2)
    timed2 = time_predict(model_a2, time_on)
    keep2 = beats(m2, best_metrics)
    rec2 = arm_record("A2", m2, model_a2, train_s2, timed2, keep2, {"stacked_on": best_name})
    arms.append(rec2)
    if keep2:
        best_name, best_metrics, best_model, best_scores = "A2", m2, model_a2, sc2

    # A3: plus per-concept hybrid, choices from val only
    t0 = time.perf_counter()
    choice = hybrid_choice(
        val_gold, best_scores, best_model["threshold"], names_map, NAMES_THRESHOLD, best_model["concepts"]
    )
    hy_scores = apply_hybrid(
        best_scores, best_model["threshold"], names_map, NAMES_THRESHOLD, choice, val_gold.keys()
    )
    m3 = val_metrics(val_gold, hy_scores, 0.5, list(choice), rare, common)
    train_s3 = time.perf_counter() - t0
    # prediction time: model predict plus the choice merge
    def predict_hybrid(items):
        sc = predict_items(best_model, items)
        return apply_hybrid(sc, best_model["threshold"], names_map, NAMES_THRESHOLD, choice, [key_of(it) for it in items])

    predict_hybrid(time_on)
    t1 = time.perf_counter()
    for _ in range(PREDICT_REPEATS):
        predict_hybrid(time_on)
    elapsed = time.perf_counter() - t1
    n = max(1, len(time_on) * PREDICT_REPEATS)
    ms_per_file = (elapsed / n) * 1000.0
    timed3 = {
        "repeats": PREDICT_REPEATS,
        "n_items": len(time_on),
        "elapsed_s": round(elapsed, 6),
        "predict_ms_per_file": round(ms_per_file, 6),
        "predict_ms_per_1000": round(ms_per_file * 1000.0, 3),
    }
    model_a3 = dict(best_model)
    model_a3["hybrid_choice"] = choice
    model_a3["hybrid_names_threshold"] = NAMES_THRESHOLD
    keep3 = beats(m3, best_metrics)
    n_model = sum(1 for v in choice.values() if v == "model")
    rec3 = arm_record("A3", m3, model_a3, train_s3, timed3, keep3, {
        "stacked_on": best_name,
        "n_choice_model": n_model,
        "n_choice_names": len(choice) - n_model,
    })
    arms.append(rec3)
    final_choice = None
    if keep3:
        best_name, best_metrics, best_model = "A3", m3, model_a3
        final_choice = choice

    # final pick: refit on all official train with the kept config; held-out once
    final_l2 = best_model["l2"]
    final_mode = best_model["weight_mode"]
    t0 = time.perf_counter()
    final_model = fit_arm(official_train, l2=final_l2, weight_mode=final_mode, threshold_items=official_train)
    if final_choice is not None:
        final_model["hybrid_choice"] = final_choice
        final_model["hybrid_names_threshold"] = NAMES_THRESHOLD
    final_train_s = time.perf_counter() - t0

    heldout = {}
    sets = ct._set_ids(corpus)
    for split in ("heldout_structured", "heldout_flat"):
        items = [it for it in features["items"] if it["repo"] in sets[split]]
        gold = gold_of(items)
        sc = predict_items(final_model, items)
        th = final_model["threshold"]
        concepts = final_model["concepts"]
        if final_choice is not None:
            trained = [c["id"] for c in tax["concepts"] if c.get("status") == "trained"]
            sc = apply_hybrid(
                sc, th, names_map, NAMES_THRESHOLD, final_choice, gold.keys(),
                concept_ids=trained,
            )
            th = 0.5
            concepts = trained
        ev = evaluate_split(gold, sc, th, concepts)
        # per-concept vs names baseline on this official split, from committed baseline-run
        heldout[split] = {
            "items": ev["items"],
            "micro": ev["micro"],
            "macro": ev["macro"],
            "per_concept": ev.get("per_concept") or {},
        }

    baseline = json.loads((dirpath / "baseline-run.json").read_text(encoding="utf-8"))
    wins = {}
    for split, ev in heldout.items():
        base = baseline["configs"]["names"][split]
        bpc = base.get("per_concept") or {}
        mpc = ev.get("per_concept") or {}
        beat = []
        for cid in sorted(set(bpc) | set(mpc)):
            mf = (mpc.get(cid) or {}).get("f1", 0.0)
            bf = (bpc.get(cid) or {}).get("f1", 0.0)
            sup = (mpc.get(cid) or {}).get("tp", 0) + (mpc.get(cid) or {}).get("fn", 0)
            if mf > bf:
                beat.append({"id": cid, "model_f1": mf, "names_f1": bf, "support": sup})
        wins[split] = beat
        ev["names_micro_f1"] = base["micro"]["f1"]
        ev["names_macro_f1"] = base["macro"]["f1"]
        ev["beats_names_micro"] = ev["micro"]["f1"] > base["micro"]["f1"]
        ev["beats_names_macro"] = ev["macro"]["f1"] > base["macro"]["f1"]

    run = {
        "version": "1.0.0",
        "seed": SEED,
        "taxonomy_version": tax["version"],
        "corpus_version": corpus["version"],
        "val_rule": "sorted official train repo ids, index % 5 == 4",
        "val_repos": val_ids,
        "n_inner": len(inner),
        "n_val": len(val),
        "rare_max_train_pos": RARE_MAX_TRAIN_POS,
        "n_rare": len(rare),
        "n_common": len(common),
        "rare": sorted(rare),
        "common": sorted(common),
        "inner_train_positives": pos_counts,
        "l2_grid": L2_GRID,
        "names_threshold": NAMES_THRESHOLD,
        "predict_repeats": PREDICT_REPEATS,
        "predict_timed_on": "official train items (inner plus val)",
        "drops_applied": False,
        "arms": arms,
        "best_arm": best_name,
        "final": {
            "arm": best_name,
            "l2": final_l2,
            "weight_mode": final_mode,
            "threshold": final_model["threshold"],
            "hybrid": final_choice is not None,
            "n_train": len(official_train),
            "train_s": round(final_train_s, 6),
            "model_bytes": model_bytes(final_model),
            "heldout": heldout,
            "beats_names": wins,
        },
    }
    return run, final_model


def pin_fields(run: dict) -> dict:
    """accuracy and config, without wall-clock times, for check."""
    arms = []
    for a in run["arms"]:
        arms.append({
            "arm": a["arm"],
            "kept": a["kept"],
            "l2": a["l2"],
            "weight_mode": a["weight_mode"],
            "threshold": a["threshold"],
            "model_bytes": a["model_bytes"],
            "val": a["val"],
            **{k: a[k] for k in ("grid", "stacked_on", "n_choice_model", "n_choice_names", "note") if k in a},
        })
    final = dict(run["final"])
    final = {k: v for k, v in final.items() if k != "train_s"}
    out = {k: v for k, v in run.items() if k != "arms"}
    out["arms"] = arms
    out["final"] = final
    return out


def run_check(dirpath: Path, features_path: Path, names_path: Path, run_path: Path) -> list[str]:
    committed = json.loads(run_path.read_text(encoding="utf-8"))
    fresh, _ = run_ab(dirpath, features_path, names_path)
    a = pin_fields(committed)
    b = pin_fields(fresh)
    errs = []
    if _dump(a) != _dump(b):
        errs.append("retrained A/B accuracy does not match the committed run file")
        errs.append(
            "committed pin sha256 "
            + hashlib.sha256(_dump(a).encode()).hexdigest()
            + " retrained "
            + hashlib.sha256(_dump(b).encode()).hexdigest()
        )
    return errs



DEFAULT_SOFT_GATE_ALPHAS = (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0)
Key = tuple[str, str, str]
ClassThresholds = Mapping[str, float] | None


def class_threshold(cid: str, default: float, overrides: ClassThresholds) -> float:
    """the threshold for one concept: its per-class override when set, else the default."""
    if overrides and cid in overrides:
        return float(overrides[cid])
    return default


def shift_scores_for_classes(
    scores: dict[Key, dict[str, float]],
    default: float,
    overrides: ClassThresholds,
) -> dict[Key, dict[str, float]]:
    """shift each overridden concept's scores so a single >= default test applies its own threshold.

    v >= th_c holds exactly when v + (default - th_c) >= default, so evaluate() with the
    default threshold then judges each concept at its per-class threshold.
    """
    if not overrides:
        return scores
    return {
        k: {c: (float(v) + default - float(overrides[c]) if c in overrides else v) for c, v in row.items()}
        for k, row in scores.items()
    }


DEFAULT_OR_UNION_GRID = (0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90)


def sigmoid(x: float) -> float:
    """logistic sigmoid."""
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-x))
    ex = math.exp(x)
    return ex / (1.0 + ex)


def soft_gate_fit(
    val_gold: dict[tuple[str, str, str], set[str]],
    model_scores: dict[tuple[str, str, str], dict[str, float]],
    model_threshold: float,
    names_scores: dict[tuple[str, str, str], dict[str, float]],
    names_threshold: float,
    concept_ids: list[str],
    alphas: tuple[float, ...] = DEFAULT_SOFT_GATE_ALPHAS,
    min_sup: int = 2,
    slope: float = 8.0,
    class_thresholds: ClassThresholds = None,
) -> dict[str, float]:
    """Per-concept 2-feature soft gating (S6), fitted on validation only.

    It combines calibrated model and names sigmoids:
      alpha * sigmoid(slope * (model - th_m)) + (1 - alpha) * sigmoid(slope * (names - th_n))
    Concepts with fewer than min_sup validation positives stay at alpha=0.0 (names).
    Any tie breaks toward the smaller alpha (toward names).
    """
    keys = list(val_gold.keys())
    sup: Counter[str] = Counter()
    for g in val_gold.values():
        for cid in g:
            sup[cid] += 1
    chosen: dict[str, float] = {}
    for cid in concept_ids:
        if sup[cid] < min_sup:
            chosen[cid] = 0.0
            continue
        best_a = 0.0
        best_f1 = -1.0
        for a in alphas:
            tp = fp = fn = 0
            for k in keys:
                nv = float(names_scores.get(k, {}).get(cid, 0.0))
                if a == 0.0:
                    pred = nv >= class_threshold(cid, names_threshold, class_thresholds)
                else:
                    mv = float(model_scores.get(k, {}).get(cid, 0.0))
                    ns = sigmoid(slope * (nv - class_threshold(cid, names_threshold, class_thresholds)))
                    ms = sigmoid(slope * (mv - class_threshold(cid, model_threshold, class_thresholds)))
                    pred = (a * ms + (1.0 - a) * ns) >= 0.5
                truth = cid in val_gold[k]
                if pred and truth:
                    tp += 1
                elif pred and not truth:
                    fp += 1
                elif not pred and truth:
                    fn += 1
            denom = 2 * tp + fp + fn
            f1 = (2.0 * tp / denom) if denom else 0.0
            if f1 > best_f1 + 1e-12:
                best_f1 = f1
                best_a = float(a)
        chosen[cid] = best_a
    return chosen


def soft_gate_apply(
    alphas: dict[str, float],
    model_scores: dict[tuple[str, str, str], dict[str, float]],
    model_threshold: float,
    names_scores: dict[tuple[str, str, str], dict[str, float]],
    names_threshold: float,
    keys: list[tuple[str, str, str]],
    concept_ids: list[str],
    slope: float = 8.0,
    class_thresholds: ClassThresholds = None,
) -> dict[tuple[str, str, str], dict[str, float]]:
    """Apply frozen per-concept S6 soft-gate alphas (threshold at 0.5)."""
    out: dict[tuple[str, str, str], dict[str, float]] = {}
    for k in keys:
        nmap = names_scores.get(k, {})
        mmap = model_scores.get(k, {})
        row: dict[str, float] = {}
        for cid in concept_ids:
            a = float(alphas.get(cid, 0.0))
            nv = float(nmap.get(cid, 0.0))
            if a == 0.0:
                row[cid] = 1.0 if nv >= class_threshold(cid, names_threshold, class_thresholds) else 0.0
            else:
                mv = float(mmap.get(cid, 0.0))
                ns = sigmoid(slope * (nv - class_threshold(cid, names_threshold, class_thresholds)))
                ms = sigmoid(slope * (mv - class_threshold(cid, model_threshold, class_thresholds)))
                row[cid] = a * ms + (1.0 - a) * ns
        out[k] = row
    return out


def or_union_fit(
    val_gold: dict[tuple[str, str, str], set[str]],
    model_scores: dict[tuple[str, str, str], dict[str, float]],
    names_scores: dict[tuple[str, str, str], dict[str, float]],
    names_threshold: float,
    concept_ids: list[str],
    th_grid: tuple[float, ...] = DEFAULT_OR_UNION_GRID,
    min_sup: int = 2,
    min_gain: float = 0.02,
    class_thresholds: ClassThresholds = None,
) -> dict[str, float | None]:
    """Precision-first OR-union (S8), fitted on validation only.

    Keeps names >= names_threshold intact; adds model >= th_c only if
    val support >= min_sup and val F1 improves by at least min_gain.
    It keeps the higher threshold on a tie.
    """
    keys = list(val_gold.keys())
    sup: Counter[str] = Counter()
    for g in val_gold.values():
        for cid in g:
            sup[cid] += 1
    add_th: dict[str, float | None] = {}
    for cid in concept_ids:
        if sup[cid] < min_sup:
            add_th[cid] = None
            continue
        tp0 = fp0 = fn0 = 0
        for k in keys:
            pred = float(names_scores.get(k, {}).get(cid, 0.0)) >= class_threshold(cid, names_threshold, class_thresholds)
            truth = cid in val_gold[k]
            if pred and truth:
                tp0 += 1
            elif pred and not truth:
                fp0 += 1
            elif not pred and truth:
                fn0 += 1
        d0 = 2 * tp0 + fp0 + fn0
        f1_base = (2.0 * tp0 / d0) if d0 else 0.0
        best_th: float | None = None
        best_f1 = f1_base + min_gain - 1e-12
        for th in reversed(th_grid):
            tp = fp = fn = 0
            for k in keys:
                pred = (
                    float(names_scores.get(k, {}).get(cid, 0.0)) >= class_threshold(cid, names_threshold, class_thresholds)
                    or float(model_scores.get(k, {}).get(cid, 0.0)) >= th
                )
                truth = cid in val_gold[k]
                if pred and truth:
                    tp += 1
                elif pred and not truth:
                    fp += 1
                elif not pred and truth:
                    fn += 1
            d = 2 * tp + fp + fn
            f1 = (2.0 * tp / d) if d else 0.0
            if f1 > best_f1 + 1e-12:
                best_f1 = f1
                best_th = float(th)
        add_th[cid] = best_th
    return add_th


def or_union_apply(
    add_th: dict[str, float | None],
    model_scores: dict[tuple[str, str, str], dict[str, float]],
    names_scores: dict[tuple[str, str, str], dict[str, float]],
    names_threshold: float,
    keys: list[tuple[str, str, str]],
    concept_ids: list[str],
    class_thresholds: ClassThresholds = None,
) -> dict[tuple[str, str, str], dict[str, float]]:
    """Apply frozen per-concept S8 OR-union thresholds (threshold at 0.5)."""
    out: dict[tuple[str, str, str], dict[str, float]] = {}
    for k in keys:
        nmap = names_scores.get(k, {})
        mmap = model_scores.get(k, {})
        row: dict[str, float] = {}
        for cid in concept_ids:
            pred = float(nmap.get(cid, 0.0)) >= class_threshold(cid, names_threshold, class_thresholds)
            th = add_th.get(cid)
            if (not pred) and (th is not None) and (float(mmap.get(cid, 0.0)) >= th):
                pred = True
            row[cid] = 1.0 if pred else 0.0
        out[k] = row
    return out


def repo_bootstrap_ci(
    gold: dict[tuple[str, str, str], set[str]],
    scores_arm: dict[tuple[str, str, str], dict[str, float]],
    th_arm: float,
    scores_base: dict[tuple[str, str, str], dict[str, float]],
    th_base: float,
    concept_ids: list[str],
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """paired bootstrap 95% CI across repos on micro F1 delta (arm - base)."""
    by_repo: dict[str, list[tuple[str, str, str]]] = {}
    for k in gold:
        by_repo.setdefault(k[0], []).append(k)
    repos = sorted(by_repo)
    if not repos:
        return {"diff": 0.0, "lo": 0.0, "hi": 0.0}

    def _repo_counts(scores: dict, th: float) -> dict[str, tuple[int, int, int]]:
        counts: dict[str, tuple[int, int, int]] = {}
        for r in repos:
            tp = fp = fn = 0
            for k in by_repo[r]:
                smap = scores.get(k, {})
                gset = gold[k]
                for cid in concept_ids:
                    p = float(smap.get(cid, 0.0)) >= th
                    t = cid in gset
                    if p and t:
                        tp += 1
                    elif p and not t:
                        fp += 1
                    elif not p and t:
                        fn += 1
            counts[r] = (tp, fp, fn)
        return counts

    c_arm = _repo_counts(scores_arm, th_arm)
    c_base = _repo_counts(scores_base, th_base)

    def _micro_f1(counts: dict[str, tuple[int, int, int]], sample: list[str]) -> float:
        tp = sum(counts[r][0] for r in sample)
        fp = sum(counts[r][1] for r in sample)
        fn = sum(counts[r][2] for r in sample)
        d = 2 * tp + fp + fn
        return (2.0 * tp / d) if d else 0.0

    obs = _micro_f1(c_arm, repos) - _micro_f1(c_base, repos)
    rng = random.Random(seed)
    n_r = len(repos)
    diffs: list[float] = []
    for _ in range(n_boot):
        sample = [repos[rng.randrange(n_r)] for _ in range(n_r)]
        diffs.append(_micro_f1(c_arm, sample) - _micro_f1(c_base, sample))
    diffs.sort()
    lo_idx = max(0, int(0.025 * (n_boot - 1)))
    hi_idx = min(n_boot - 1, int(0.975 * (n_boot - 1)))
    return {
        "diff": round(obs, 3),
        "lo": round(diffs[lo_idx], 3),
        "hi": round(diffs[hi_idx], 3),
    }


def load_external_scores(path: Path) -> dict[tuple[str, str, str], dict[str, float]]:
    """Load external model scores from a JSON file in ab-names-scores item format (warm-cached)."""
    blob = model_warm.load_json_artifact(path)
    items = blob["items"] if isinstance(blob, dict) and "items" in blob else blob
    out: dict[tuple[str, str, str], dict[str, float]] = {}
    for row in items:
        key = (row["repo"], row["kind"], row["path"])
        out[key] = {k: float(v) for k, v in row["scores"].items()}
    return out


def evaluate_hybrid_arm(
    dirpath: Path,
    model_scores: dict[tuple[str, str, str], dict[str, float]],
    model_threshold: float = 0.5,
    mode: str = "soft-gate",
    names_path: Path | None = None,
    min_sup: int = 2,
    min_gain: float = 0.02,
    n_boot: int = 1000,
    seed: int = 42,
    class_thresholds: ClassThresholds = None,
) -> dict:
    """frozen #98 evaluation: fit hybrid gate on val only, score held-out once.

    class_thresholds holds per-concept overrides (concept id -> threshold in [0.0, 1.0]);
    an overridden concept is judged at its own threshold on both the model and names side.
    """
    tax, corpus, labels = cb.load(dirpath)
    trained = sorted(
        c["id"] for c in tax["concepts"] if c.get("status") == "trained"
    )
    train_repos = sorted(r["id"] for r in corpus["repos"] if r["split"] == "train")
    val_repos = val_repo_ids(train_repos)
    hs_repos = sorted(r["id"] for r in corpus["repos"] if r["split"] == "heldout_structured")
    hf_repos = sorted(r["id"] for r in corpus["repos"] if r["split"] == "heldout_flat")

    names_file = names_path or (dirpath / NAMES_SCORES_NAME)
    names_blob = model_warm.load_json_artifact(names_file)
    names_scores = {
        (r["repo"], r["kind"], r["path"]): {k: float(v) for k, v in r["scores"].items()}
        for r in names_blob["items"]
    }
    names_th = float(names_blob.get("threshold", 0.3))

    val_gold = cb.gold_of(labels, val_repos)
    hs_gold = cb.gold_of(labels, hs_repos)
    hf_gold = cb.gold_of(labels, hf_repos)
    all_keys = list(val_gold.keys()) + list(hs_gold.keys()) + list(hf_gold.keys())

    gate_info: dict = {}
    if mode == "soft-gate":
        alphas = soft_gate_fit(
            val_gold, model_scores, model_threshold, names_scores, names_th, trained, min_sup=min_sup,
            class_thresholds=class_thresholds,
        )
        hybrid_scores = soft_gate_apply(
            alphas, model_scores, model_threshold, names_scores, names_th, all_keys, trained,
            class_thresholds=class_thresholds,
        )
        gate_info = {"nonzero_alphas": {k: v for k, v in sorted(alphas.items()) if v > 0.0}}
    elif mode == "or-union":
        add_th = or_union_fit(
            val_gold, model_scores, names_scores, names_th, trained, min_sup=min_sup, min_gain=min_gain,
            class_thresholds=class_thresholds,
        )
        hybrid_scores = or_union_apply(
            add_th, model_scores, names_scores, names_th, all_keys, trained,
            class_thresholds=class_thresholds,
        )
        gate_info = {"add_thresholds": {k: v for k, v in sorted(add_th.items()) if v is not None}}
    elif mode == "switch":
        choice = hybrid_choice(val_gold, model_scores, model_threshold, names_scores, names_th, trained,
                               class_thresholds=class_thresholds)
        hybrid_scores = apply_hybrid(
            model_scores, model_threshold, names_scores, names_th, choice, all_keys, concept_ids=trained,
            class_thresholds=class_thresholds,
        )
        gate_info = {"model_concepts": sorted(k for k, v in choice.items() if v == "model")}
    else:
        raise ValueError(f"unknown hybrid mode: {mode}")

    splits: dict[str, dict] = {}
    for name, gold in (("val", val_gold), ("heldout_structured", hs_gold), ("heldout_flat", hf_gold)):
        ev_arm = cb.evaluate(gold, hybrid_scores, 0.5, trained)
        ev_names = cb.evaluate(gold, shift_scores_for_classes(names_scores, names_th, class_thresholds), names_th, trained)
        ci = repo_bootstrap_ci(
            gold, hybrid_scores, 0.5, shift_scores_for_classes(names_scores, names_th, class_thresholds), names_th,
            trained, n_boot=n_boot, seed=seed
        )
        splits[name] = {
            "micro_f1": round(ev_arm["micro"]["f1"], 3),
            "macro_f1": round(ev_arm["macro"]["f1"], 3),
            "names_micro_f1": round(ev_names["micro"]["f1"], 3),
            "names_macro_f1": round(ev_names["macro"]["f1"], 3),
            "ci_vs_names": ci,
        }

    return {
        "mode": mode,
        "model_threshold": model_threshold,
        "names_threshold": names_th,
        "val_repos": val_repos,
        "gate": gate_info,
        "splits": splits,
    }


def format_hybrid_md(report: dict) -> str:
    """Format a frozen-eval hybrid report as compact Markdown."""
    lines = [
        f"hybrid mode: {report['mode']} (model th={report['model_threshold']}, names th={report['names_threshold']})",
        "",
        "| split | hybrid micro | hybrid macro | names micro | names macro | 95% ci vs names |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for name in ("val", "heldout_structured", "heldout_flat"):
        sp = report["splits"][name]
        ci = sp["ci_vs_names"]
        ci_str = f"[{ci['lo']:+.3f}, {ci['hi']:+.3f}]"
        lines.append(
            f"| {name} | {sp['micro_f1']:.3f} | {sp['macro_f1']:.3f} "
            f"| {sp['names_micro_f1']:.3f} | {sp['names_macro_f1']:.3f} | {ci_str} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["extract-names", "run", "check", "score-hybrid"])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--clones", type=Path)
    ap.add_argument("--features", type=Path)
    ap.add_argument("--names-scores", type=Path)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--model-scores", type=Path, help="external model probability JSON for score-hybrid")
    ap.add_argument("--repo", type=Path, default=None, help="repo root to read rco.toml [concepts]/[filters] from")
    ap.add_argument("--model-threshold", type=float, default=None,
                    help="explicit model threshold in [0.0, 1.0] (default 0.5 unless --filter-preset/--threshold/--repo is set)")
    ap.add_argument("--filter-preset", choices=rco_filters.PRESET_NAMES, default=None,
                    help=rco_filters.FILTER_HELP_TEXT)
    ap.add_argument("--threshold", type=float, default=None,
                    help="global filter threshold override in [0.0, 1.0] (beats --filter-preset and rco.toml)")
    ap.add_argument("--class-threshold", action="append", default=[], metavar="CLASS=FLOAT",
                    help="per-class threshold override in [0.0, 1.0] (repeatable; highest precedence)")
    ap.add_argument("--mode", choices=["soft-gate", "or-union", "switch"], default="soft-gate")
    ap.add_argument("--min-sup", type=int, default=2)
    ap.add_argument("--min-gain", type=float, default=0.02)
    ap.add_argument("--n-boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--format", choices=["md", "json"], default="md")
    a = ap.parse_args(argv)
    features_path = a.features or (a.dir / FEATURES_NAME)
    names_path = a.names_scores or (a.dir / NAMES_SCORES_NAME)
    run_path = a.run or (a.dir / RUN_NAME)
    model_path = a.model or (a.dir / MODEL_NAME)
    if a.cmd == "extract-names":
        if a.clones is None:
            ap.error("extract-names needs --clones")
        blob = extract_names_scores(a.dir, a.clones)
        names_path.write_text(_dump(blob), encoding="ascii")
        print(json.dumps({"wrote": str(names_path), "n_items": blob["n_items"]}, indent=1))
        return 0
    if a.cmd == "run":
        run, model = run_ab(a.dir, features_path, names_path)
        run_path.write_text(_dump(run), encoding="ascii")
        model_path.write_text(_dump(model), encoding="ascii")
        summary = {
            "wrote_run": str(run_path),
            "wrote_model": str(model_path),
            "best_arm": run["best_arm"],
            "val_repos": run["val_repos"],
            "arms": [
                {
                    "arm": x["arm"],
                    "kept": x["kept"],
                    "val_micro_f1": x["val"]["micro_f1"],
                    "val_macro_f1": x["val"]["macro_f1"],
                    "rare_micro_f1": x["val"]["rare_micro_f1"],
                    "common_micro_f1": x["val"]["common_micro_f1"],
                    "predict_ms_per_file": x["predict_ms_per_file"],
                    "model_bytes": x["model_bytes"],
                }
                for x in run["arms"]
            ],
            "heldout": {
                k: {
                    "micro_f1": v["micro"]["f1"],
                    "macro_f1": v["macro"]["f1"],
                    "names_micro_f1": v["names_micro_f1"],
                    "beats": v["beats_names_micro"],
                }
                for k, v in run["final"]["heldout"].items()
            },
        }
        print(json.dumps(summary, indent=1, sort_keys=True))
        return 0
    if a.cmd == "check":
        errs = run_check(a.dir, features_path, names_path, run_path)
        print(json.dumps({"ok": not errs, "errors": errs}, indent=1))
        return 1 if errs else 0
    if a.cmd == "score-hybrid":
        if a.model_scores is None:
            ap.error("score-hybrid needs --model-scores")
        use_filter_cfg = (
            a.repo is not None
            or a.filter_preset is not None
            or a.threshold is not None
            or bool(a.class_threshold)
        )
        class_ths: dict[str, float] = {}
        if use_filter_cfg:
            try:
                base_cfg = rco_config.load(a.repo).concepts if a.repo is not None else rco_filters.FilterConfig()
                cli_ov = rco_filters.parse_class_thresholds(a.class_threshold)
                resolved = base_cfg.resolve(
                    cli_preset=a.filter_preset,
                    cli_threshold=a.threshold,
                    cli_overrides=cli_ov,
                )
                if a.threshold is not None:
                    rco_filters.validate_threshold(a.threshold, "--threshold")
            except rco_output.UsageError as e:
                ap.error(str(e))
            except OSError as e:
                ap.error(f"--repo {a.repo}: {e}")
            eff_model_th = a.model_threshold if a.model_threshold is not None else resolved.model_threshold_for()
            class_ths = dict(resolved.overrides)
        else:
            resolved = None
            eff_model_th = 0.5 if a.model_threshold is None else a.model_threshold
        ext = load_external_scores(a.model_scores)
        rep = evaluate_hybrid_arm(
            a.dir,
            ext,
            model_threshold=eff_model_th,
            mode=a.mode,
            names_path=names_path,
            min_sup=a.min_sup,
            min_gain=a.min_gain,
            n_boot=a.n_boot,
            seed=a.seed,
            class_thresholds=class_ths,
        )
        if resolved is not None:
            rep["filter_config"] = resolved.describe()
        if a.format == "json":
            print(json.dumps(rep, indent=1, sort_keys=True))
        else:
            print(format_hybrid_md(rep), end="")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
