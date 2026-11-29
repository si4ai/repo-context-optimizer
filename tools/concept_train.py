#!/usr/bin/env python3
"""TF-IDF plus logistic regression for card 1376 (rco-concept-tfidf-lr).

Train a deterministic multi-label model on the card 1338 labels, using
TF-IDF over paths, identifiers, imports and docstring first lines, then
one-versus-rest logistic regression. Standard library only. No LLM.
Same seed and same feature file produce the same model bytes.

  python3 tools/concept_train.py extract --clones CLONES [--dir DIR] [--features FEATURES]
  python3 tools/concept_train.py train   [--dir DIR] [--features FEATURES] [--model MODEL] [--run RUN]
  python3 tools/concept_train.py check   [--dir DIR] [--features FEATURES] [--model MODEL] [--run RUN]

extract  reads each labelled item from the pinned clones and writes a
         lowercase token list per item (no repo source is copied).
train    fits the model on the train split, picks a threshold on train
         micro F1, scores the held-out splits, writes the model and a
         comparison against the committed no-ML `names` baseline.
check    retrains from the feature file and asserts the model bytes and
         run numbers match the committed files.

The model is a JSON file of plain numbers. Nothing here is imported by
the rco runtime package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import concept_baseline as cb  # noqa: E402

DEFAULT_DIR = cb.DEFAULT_DIR
FEATURES_NAME = "tfidf-features.json"
MODEL_NAME = "model-tfidf-lr.json"
RUN_NAME = "model-tfidf-lr-run.json"
SEED = 0
# hyperparameters are fixed, not searched after looking at held-out scores.
MIN_DF = 2
MAX_VOCAB = 4000
L2 = 1.0
EPOCHS = 120
LR_STEP = 0.8
# probability thresholds tried on the train split (same idea as the baseline).
THRESHOLDS = [round(0.10 + 0.05 * i, 2) for i in range(17)]  # 0.10 .. 0.90
# A concept can be marked dropped only when it has at least this many
# gold positives on heldout_structured (or heldout_flat if structured is 0).
MIN_SUPPORT_TO_DROP = 3
SPLIT_SETS = ("train", "heldout_structured", "heldout_flat")


def _tok_word(s: str) -> list[str]:
    """lowercase tokens; keep the whole snake/camel form and its parts."""
    out: list[str] = []
    for raw in re.split(r"[^A-Za-z0-9_]+", s.lower()):
        if len(raw) < 2:
            continue
        out.append(raw)
        for part in cb.tokens(raw):
            if len(part) >= 2 and part not in out:
                out.append(part)
    return out


def item_tokens(kind: str, path: str, ev: dict) -> list[str]:
    """Build the bag of lowercase tokens for one labelled item."""
    bag: list[str] = []
    bag.extend(_tok_word(path))
    bag.append(kind)
    for part in path.split("/"):
        bag.extend(_tok_word(part))
    if kind == "module":
        for name in ev.get("files") or []:
            bag.extend(_tok_word(name))
    bag.extend(_tok_word(ev.get("doc") or ""))
    for name in ev.get("defs") or []:
        bag.extend(_tok_word(name))
    for name in ev.get("imports") or []:
        bag.extend(_tok_word(name))
    return bag


def extract_features(dirpath: Path, clones: Path) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    errs = cb.check(tax, corpus, labels)
    if errs:
        raise SystemExit("check failed:\n" + "\n".join(errs))
    repos = {r["id"]: r for r in corpus["repos"]}
    items_out = []
    for rid, lab in sorted(labels.items()):
        r = repos[rid]
        clone = clones / rid
        if not (clone / ".git").is_dir():
            raise SystemExit(f"{rid}: no checkout at {clone}; run concept_baseline.py fetch first")
        head = cb.git(clone, "rev-parse", "HEAD").strip()
        if head != r["sha"]:
            raise SystemExit(f"{rid}: checkout is at {head}, corpus pins {r['sha']}")
        files = cb.code_files(clone)
        edges, ext = cb.graph_and_externals(clone, files)
        wanted = {(it["kind"], it["path"]): it for it in lab["items"]}
        for (kind, path), it in sorted(wanted.items()):
            ev = cb.evidence(clone, path, kind, files)
            if kind == "file":
                ev["imports"] = sorted(ext.get(path, ()))[:12]
            tokens = item_tokens(kind, path, ev)
            # store unique-preserving lowercase tokens; counts kept via Counter later
            items_out.append({
                "repo": rid,
                "sha": r["sha"],
                "split": r["split"],
                "layout": r["layout"],
                "kind": kind,
                "path": path,
                "tokens": tokens,
                "concepts": sorted({c["id"] for c in it["concepts"]}),
            })
    return {
        "version": "1.0.0",
        "taxonomy_version": tax["version"],
        "corpus_version": corpus["version"],
        "labelled_taxonomy_version": corpus["taxonomy_version"],
        "seed": SEED,
        "n_items": len(items_out),
        "items": items_out,
    }


def _set_ids(corpus: dict) -> dict[str, list[str]]:
    repos = corpus["repos"]
    return {
        "train": [r["id"] for r in repos if r["split"] == "train"],
        "heldout_structured": [r["id"] for r in repos if r["split"] == "heldout" and r["layout"] == "structured"],
        "heldout_flat": [r["id"] for r in repos if r["split"] == "heldout" and r["layout"] == "flat"],
    }


def _split_of(item: dict, sets: dict[str, list[str]]) -> str | None:
    rid = item["repo"]
    for name, rids in sets.items():
        if rid in rids:
            return name
    return None


def build_vocab(train_items: list[dict]) -> tuple[list[str], list[float]]:
    df: Counter[str] = Counter()
    for it in train_items:
        df.update(set(it["tokens"]))
    # stable: sort by -df, then token
    cands = [(tok, n) for tok, n in df.items() if n >= MIN_DF]
    cands.sort(key=lambda kn: (-kn[1], kn[0]))
    vocab = [tok for tok, _ in cands[:MAX_VOCAB]]
    n = len(train_items)
    idf = [math.log((1.0 + n) / (1.0 + df[tok])) + 1.0 for tok in vocab]
    return vocab, idf


def vectorize(tokens: list[str], vocab_index: dict[str, int], idf: list[float]) -> list[float]:
    tf: Counter[str] = Counter(tokens)
    v = [0.0] * len(idf)
    for tok, c in tf.items():
        i = vocab_index.get(tok)
        if i is None:
            continue
        v[i] = (1.0 + math.log(c)) * idf[i]
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


def _dot(w: list[float], x: list[float]) -> float:
    return sum(a * b for a, b in zip(w, x))


def _sparse(x: list[float]) -> list[tuple[int, float]]:
    """Non-zero (index, value) pairs. Same math as a dense dot, fewer ops."""
    return [(i, v) for i, v in enumerate(x) if v != 0.0]


def _dot_sparse(w: list[float], x: list[tuple[int, float]]) -> float:
    return sum(w[i] * v for i, v in x)


def _sigmoid(z: float) -> float:
    if z >= 20:
        return 1.0
    if z <= -20:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def fit_ovr(
    xs: list[list[float]],
    ys: list[int],
    l2: float = L2,
    epochs: int = EPOCHS,
    step: float = LR_STEP,
) -> tuple[list[float], float]:
    """Full-batch L2 logistic regression. No shuffle. Deterministic."""
    n = len(xs)
    d = len(xs[0]) if xs else 0
    w = [0.0] * d
    b = 0.0
    # class-balanced example weights, fixed from the train labels
    n_pos = sum(ys)
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return w, b
    wp = n / (2.0 * n_pos)
    wn = n / (2.0 * n_neg)
    # sparse features: most TF-IDF coordinates are zero
    xs_s = [_sparse(x) for x in xs]
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for x, y in zip(xs_s, ys):
            p = _sigmoid(_dot_sparse(w, x) + b)
            err = (p - y) * (wp if y == 1 else wn)
            for i, xi in x:
                gw[i] += err * xi
            gb += err
        inv_n = 1.0 / n
        for i in range(d):
            w[i] -= step * (gw[i] * inv_n + l2 * w[i])
        b -= step * (gb * inv_n)
    return w, b


def train_model(features: dict, tax: dict, corpus: dict) -> tuple[dict, callable]:
    sets = _set_ids(corpus)
    train_items = [it for it in features["items"] if _split_of(it, sets) == "train"]
    if not train_items:
        raise SystemExit("no train items in the feature file")
    vocab, idf = build_vocab(train_items)
    vindex = {t: i for i, t in enumerate(vocab)}
    xs = [vectorize(it["tokens"], vindex, idf) for it in train_items]
    # concepts with at least one train positive
    pos: dict[str, int] = Counter()
    for it in train_items:
        pos.update(it["concepts"])
    concepts = sorted(pos)
    weights = {}
    bias = {}
    for cid in concepts:
        ys = [1 if cid in it["concepts"] else 0 for it in train_items]
        w, b = fit_ovr(xs, ys)
        weights[cid] = [round(v, 8) for v in w]
        bias[cid] = round(b, 8)
    # scores on train to pick a threshold
    train_scores = {}
    train_gold = {}
    for it, x in zip(train_items, xs):
        key = (it["repo"], it["kind"], it["path"])
        train_gold[key] = set(it["concepts"])
        train_scores[key] = {cid: _sigmoid(_dot(weights[cid], x) + bias[cid]) for cid in concepts}

    def eval_at(gold, scores, t):
        return cb.evaluate(gold, scores, t, concepts)

    best = max(THRESHOLDS, key=lambda t: (eval_at(train_gold, train_scores, t)["micro"]["f1"], -t))
    model = {
        "version": "1.0.0",
        "algorithm": "tfidf-ovr-lr",
        "seed": SEED,
        "min_df": MIN_DF,
        "max_vocab": MAX_VOCAB,
        "l2": L2,
        "epochs": EPOCHS,
        "lr": LR_STEP,
        "taxonomy_version": tax["version"],
        "corpus_version": corpus["version"],
        "labelled_taxonomy_version": features.get("labelled_taxonomy_version"),
        "n_train": len(train_items),
        "vocab": vocab,
        "idf": [round(v, 8) for v in idf],
        "concepts": concepts,
        "weights": weights,
        "bias": bias,
        "threshold": best,
    }
    return model, (lambda tokens: vectorize(tokens, vindex, model["idf"]))


def predict_features(features: dict, model: dict, sets: dict[str, list[str]]) -> dict[str, dict]:
    vindex = {t: i for i, t in enumerate(model["vocab"])}
    idf = model["idf"]
    th = model["threshold"]
    concepts = model["concepts"]
    weights = model["weights"]
    bias = model["bias"]
    out = {name: {"gold": {}, "scores": {}} for name in SPLIT_SETS}
    for it in features["items"]:
        name = _split_of(it, sets)
        if name is None:
            continue
        key = (it["repo"], it["kind"], it["path"])
        x = vectorize(it["tokens"], vindex, idf)
        scores = {cid: _sigmoid(_dot(weights[cid], x) + bias[cid]) for cid in concepts}
        out[name]["gold"][key] = set(it["concepts"])
        out[name]["scores"][key] = scores
    return out


def _round_prf(d: dict) -> dict:
    # evaluate() already rounds; keep a stable subset
    return d


def compare_to_baseline(model: dict, features: dict, corpus: dict, baseline: dict) -> dict:
    sets = _set_ids(corpus)
    pred = predict_features(features, model, sets)
    th = model["threshold"]
    concepts = model["concepts"]
    names_base = baseline["configs"]["names"]
    result = {
        "taxonomy_version": model["taxonomy_version"],
        "corpus_version": model["corpus_version"],
        "algorithm": model["algorithm"],
        "seed": model["seed"],
        "threshold": th,
        "n_train": model["n_train"],
        "n_vocab": len(model["vocab"]),
        "n_concepts_trained": len(concepts),
        "baseline_config": "names",
        "baseline_taxonomy_version": baseline.get("taxonomy_version"),
        "splits": {},
        "per_concept": {},
        "overall_beats_baseline": {},
    }
    for name in SPLIT_SETS:
        gold_ids = set()
        for g in pred[name]["gold"].values():
            gold_ids |= set(g)
        # include held-out-only labels so their false negatives appear
        # in per-concept rows and in macro F1, not only in micro totals
        ev_ids = sorted(set(concepts) | gold_ids)
        ev = cb.evaluate(pred[name]["gold"], pred[name]["scores"], th, ev_ids)
        ev["items"] = len(pred[name]["gold"])
        base = names_base[name]
        result["splits"][name] = {
            "model": ev,
            "baseline": {
                "items": base["items"],
                "micro": base["micro"],
                "macro": base["macro"],
                "macro_over": base.get("macro_over"),
            },
            "beats_micro_f1": ev["micro"]["f1"] > base["micro"]["f1"],
            "beats_macro_f1": ev["macro"]["f1"] > base["macro"]["f1"],
        }
        result["overall_beats_baseline"][name] = ev["micro"]["f1"] > base["micro"]["f1"]
        # per-concept table vs baseline
        bpc = base.get("per_concept") or {}
        mpc = ev.get("per_concept") or {}
        ids = sorted(set(bpc) | set(mpc) | set(concepts))
        for cid in ids:
            m = mpc.get(cid) or cb.prf(0, 0, 0)
            b = bpc.get(cid) or cb.prf(0, 0, 0)
            support = m["tp"] + m["fn"]
            b_support = b["tp"] + b["fn"]
            result["per_concept"].setdefault(cid, {})
            result["per_concept"][cid][name] = {
                "model": m,
                "baseline": b,
                "support": support,
                "baseline_support": b_support,
                "beats_f1": m["f1"] > b["f1"],
            }
    return result


def drop_decisions(run: dict) -> list[dict]:
    """Return drop records. Only if the model beats the baseline overall
    on heldout_structured. Untrained / low-support concepts are left alone.
    """
    if not run["overall_beats_baseline"].get("heldout_structured"):
        return []
    out = []
    for cid, rows in sorted(run["per_concept"].items()):
        st = rows.get("heldout_structured") or {}
        flat = rows.get("heldout_flat") or {}
        support = st.get("support") or 0
        split = "heldout_structured"
        row = st
        if support == 0:
            support = flat.get("support") or 0
            split = "heldout_flat"
            row = flat
        if support < MIN_SUPPORT_TO_DROP:
            continue
        if row.get("beats_f1"):
            continue
        # strictly does not beat (tie or worse)
        out.append({
            "id": cid,
            "split": split,
            "support": support,
            "model_f1": row["model"]["f1"],
            "baseline_f1": row["baseline"]["f1"],
            "dropped_reason": (
                f"model F1 {row['model']['f1']} did not beat names baseline "
                f"F1 {row['baseline']['f1']} on {split} (support {support})"
            ),
            "evidence": "docs/baseline/concepts/model-tfidf-lr-run.json",
            "dropped_on": "2026-11-28",
            "revisit_when": (
                "more labels, or an A/B test that shows token value "
                "despite lower F1 than the names baseline"
            ),
        })
    return out


def apply_drops(tax: dict, drops: list[dict]) -> dict:
    by_id = {d["id"]: d for d in drops}
    concepts = []
    for c in tax["concepts"]:
        c = dict(c)
        if c["id"] in by_id:
            d = by_id[c["id"]]
            c["status"] = "dropped"
            c["dropped_reason"] = d["dropped_reason"]
            c["evidence"] = d["evidence"]
            c["dropped_on"] = d["dropped_on"]
            c["revisit_when"] = d["revisit_when"]
        concepts.append(c)
    tax = dict(tax)
    tax["concepts"] = concepts
    return tax


def _dump(obj: dict) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def build_run(model: dict, features: dict, corpus: dict, baseline: dict, apply: bool) -> dict:
    """score the model and attach drop decisions. apply=False in check."""
    run = compare_to_baseline(model, features, corpus, baseline)
    drops = drop_decisions(run)
    run["drop_decisions"] = drops
    run["drops_applied"] = bool(apply and drops)
    if not run["overall_beats_baseline"].get("heldout_structured"):
        run["drops_skipped_reason"] = (
            "the model did not beat the names baseline on held-out "
            "structured micro F1, so no concept is marked dropped"
        )
    return run


def run_train(dirpath: Path, features_path: Path, model_path: Path, run_path: Path, apply: bool) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    features = json.loads(features_path.read_text(encoding="utf-8"))
    baseline = json.loads((dirpath / "baseline-run.json").read_text(encoding="utf-8"))
    model, _ = train_model(features, tax, corpus)
    run = build_run(model, features, corpus, baseline, apply)
    model_path.write_text(_dump(model), encoding="ascii")
    run_path.write_text(_dump(run), encoding="ascii")
    drops = run["drop_decisions"]
    if apply and drops:
        new_tax = apply_drops(tax, drops)
        (dirpath / "taxonomy.json").write_text(
            json.dumps(new_tax, indent=2, ensure_ascii=True) + "\n", encoding="ascii"
        )
        errs = cb.check(*cb.load(dirpath))
        if errs:
            raise SystemExit("taxonomy check failed after drops:\n" + "\n".join(errs))
    return run


def run_check(dirpath: Path, features_path: Path, model_path: Path, run_path: Path) -> list[str]:
    tax, corpus, _ = cb.load(dirpath)
    features = json.loads(features_path.read_text(encoding="utf-8"))
    baseline = json.loads((dirpath / "baseline-run.json").read_text(encoding="utf-8"))
    committed_model = model_path.read_text(encoding="utf-8")
    committed_run = run_path.read_text(encoding="utf-8")
    model, _ = train_model(features, tax, corpus)
    # check does not apply drops; it must match the committed run file
    fresh_run = _dump(build_run(model, features, corpus, baseline, apply=False))
    fresh_model = _dump(model)
    errs = []
    if fresh_model != committed_model:
        errs.append("retrained model does not match the committed model file")
        # help a later debug without dumping weights
        a = hashlib.sha256(committed_model.encode()).hexdigest()
        b = hashlib.sha256(fresh_model.encode()).hexdigest()
        errs.append(f"committed model sha256 {a} retrained {b}")
    if fresh_run != committed_run:
        errs.append("retrained run numbers do not match the committed run file")
        a = hashlib.sha256(committed_run.encode()).hexdigest()
        b = hashlib.sha256(fresh_run.encode()).hexdigest()
        errs.append(f"committed run sha256 {a} retrained {b}")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["extract", "train", "check"])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--clones", type=Path)
    ap.add_argument("--features", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--apply-drops", action="store_true",
                    help="mark underperforming labelled concepts dropped in taxonomy.json")
    a = ap.parse_args(argv)
    features_path = a.features or (a.dir / FEATURES_NAME)
    model_path = a.model or (a.dir / MODEL_NAME)
    run_path = a.run or (a.dir / RUN_NAME)
    if a.cmd == "extract":
        if a.clones is None:
            ap.error("extract needs --clones")
        feat = extract_features(a.dir, a.clones)
        features_path.write_text(_dump(feat), encoding="ascii")
        print(json.dumps({"wrote": str(features_path), "n_items": feat["n_items"]}, indent=1))
        return 0
    if a.cmd == "train":
        run = run_train(a.dir, features_path, model_path, run_path, a.apply_drops)
        summary = {
            "wrote_model": str(model_path),
            "wrote_run": str(run_path),
            "threshold": run["threshold"],
            "n_vocab": run["n_vocab"],
            "n_concepts_trained": run["n_concepts_trained"],
            "splits": {
                k: {
                    "model_micro_f1": v["model"]["micro"]["f1"],
                    "baseline_micro_f1": v["baseline"]["micro"]["f1"],
                    "beats": v["beats_micro_f1"],
                }
                for k, v in run["splits"].items()
            },
            "n_drop_decisions": len(run["drop_decisions"]),
            "drops_applied": run["drops_applied"],
        }
        print(json.dumps(summary, indent=1, sort_keys=True))
        return 0
    if a.cmd == "check":
        errs = run_check(a.dir, features_path, model_path, run_path)
        print(json.dumps({"ok": not errs, "errors": errs}, indent=1))
        return 1 if errs else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
