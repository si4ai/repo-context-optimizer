#!/usr/bin/env python3
"""Phase 1 benchmark runner. Every arm: tune on train-only repo-grouped OOF, fit on all train,
score each held-out split exactly once. Results land in OUT/results.json and OUT/results.md.

  python run_phase1.py --pack DATA/rco_v2 --cache CACHE --out OUT --arms names,arm0
"""
from __future__ import annotations

import argparse
import warnings
import json
import pickle
import sys
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", category=FutureWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench import core, embed, models  # noqa: E402
from bench.core import ArmResult  # noqa: E402
from bench.rco_data import HELDOUT_SPLITS, load_pack  # noqa: E402

FROZEN = {"C": 10.0, "w_sil": 0.15, "th": 0.625, "min_sup": 2}  # v2 report S6 configuration


class Ctx:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.cache = embed.ShaCache(Path(a.cache) / "emb")
        self.cache_dir = Path(a.cache) / "emb"
        self.tr, self.held, self.meta = load_pack(a.pack)
        self.gold = self.tr.source == "gold"
        self.folds = core.grouped_folds(self.tr.groups, self.gold, k=5, seed=0)
        self.E = {m: self.cache.embed(m, self.tr.texts) for m in ("bge-small", "potion32m")}
        self.Eh = {m: {s: self.cache.embed(m, t.texts) for s, t in self.held.items()} for m in self.E}
        self.results: dict[str, ArmResult] = {}
        self.stash: dict = {}

    def weights(self, w_sil: float) -> np.ndarray:
        return np.where(self.gold, 1.0, w_sil)

    def score_heldout(self, t: "models.Tuned", Ph: dict) -> dict:
        return {s: core.evaluate(models.apply(t, Ph[s], self.held[s].aux), self.held[s]) for s in self.held}


def arm_names(c: Ctx) -> ArmResult:
    r = ArmResult("names", "lexical names baseline (aux >= 0.3), no model")
    r.heldout = {s: core.evaluate(c.held[s].aux >= core.NAMES_TH, c.held[s]) for s in c.held}
    r.cv = {"gold": core.evaluate(c.tr.aux[c.gold] >= core.NAMES_TH, c.tr.take(np.where(c.gold)[0]))}
    r.timing = {"cold_ms_per_file": 0.0, "cached_ms_per_file": 0.0}
    r.artifact_mb = 0.0
    return r


def lr_pipeline(c: Ctx, name: str, desc: str, X, Xh, cfg: dict, mode: str, use=None, w_override=None,
                min_sup_th: int = 3, th_all_rows: bool = False, head: str = "lr") -> tuple[ArmResult, dict]:
    """OOF -> tune on gold OOF -> refit on all train -> score held-out once."""
    w = c.weights(cfg["w_sil"]) if w_override is None else w_override
    fit = (lambda A, B, W: models.fit_lr(A, B, W, cfg["C"])) if head == "lr" else models.fit_lgbm  # noqa: E731
    P = models.oof_predict(fit, models.predict_lr, X, c.tr.Y, w, c.folds, use)
    thm = np.ones(len(c.tr), dtype=bool) if th_all_rows else None
    t = models.tune(P, c.tr.aux, c.tr.Y, c.gold, mode, min_sup_th, thm)
    gold_tab = c.tr.take(np.where(c.gold)[0])
    r = ArmResult(name, desc)
    r.cv = {
        "gold_tuned_in_sample": core.evaluate(models.apply(t, P, c.tr.aux)[c.gold], gold_tab),
        "gold": models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, mode, min_sup_th, thm),
        "all_rows_oof_raw_th": core.evaluate(P >= t.th, c.tr),
    }
    use_final = np.ones(len(w), dtype=bool) if use is None else use
    clfs = fit(X[use_final], c.tr.Y[use_final], w[use_final])
    Ph = {s: models.predict_lr(clfs, Xh[s]) for s in Xh}
    r.heldout = c.score_heldout(t, Ph)
    r.notes = {"cfg": cfg, "mode": mode, "global_th": float(np.median(t.th)),
               "nonzero_alpha": {} if t.alpha is None else {c.tr.labels[j]: float(a) for j, a in enumerate(t.alpha) if a > 0},
               "per_class_th_changed": int((t.th != np.median(t.th)).sum())}
    return r, {"P_oof": P, "Ph": Ph, "tuned": t, "clfs": clfs}


def time_arm(c: Ctx, r: ArmResult, model: str, clfs, Xh, t, extra_mb=0.0, head_mb=None) -> None:
    allh = [x for s in c.held for x in c.held[s].texts]
    cold = embed.time_cold(model, allh, c.cache_dir, threads=1)
    X = np.vstack([Xh[s] for s in c.held])
    aux = np.vstack([c.held[s].aux for s in c.held])
    head = models.time_head(models.predict_lr, clfs, X, aux, t)
    r.timing = {"cold_ms_per_file": round(cold + head, 2), "cached_ms_per_file": round(head, 3), "embed_ms_cold_1thread": round(cold, 2)}
    hm = models.lr_head_mb(clfs) if head_mb is None else head_mb
    r.artifact_mb = round(embed.model_mb(model, c.cache_dir) + hm + extra_mb, 1)


def arm0(c: Ctx) -> list[ArmResult]:
    X, Xh = c.E["bge-small"], c.Eh["bge-small"]
    out = []
    # 0-frozen: the v2 report protocol (val-selected), rerun to confirm exact reproduction
    inner = (c.tr.features["split"] != "val")
    val = c.tr.features["split"] == "val"
    w = c.weights(FROZEN["w_sil"])
    clfs_in = models.fit_lr(X[inner], c.tr.Y[inner], w[inner], FROZEN["C"])
    Pv = models.predict_lr(clfs_in, X)
    th = np.full(len(c.tr.labels), FROZEN["th"])
    alpha = core.fit_soft_gate(Pv, c.tr.aux, c.tr.Y, val, th, min_sup=FROZEN["min_sup"])
    t = models.Tuned(th, alpha, "frozen_val_s6")
    clfs = models.fit_lr(X, c.tr.Y, w, FROZEN["C"])
    Ph = {s: models.predict_lr(clfs, Xh[s]) for s in Xh}
    r = ArmResult("arm0_frozen_repro", "frozen bge-small + S6, v2-report protocol (val-picked alphas, th 0.625), re-run")
    r.cv = {"val": core.evaluate(models.apply(t, Pv, c.tr.aux)[val], c.tr.take(np.where(val)[0]))}
    r.heldout = c.score_heldout(t, Ph)
    r.notes = {"cfg": FROZEN, "nonzero_alpha": {c.tr.labels[j]: float(a) for j, a in enumerate(alpha) if a > 0}}
    time_arm(c, r, "bge-small", clfs, Xh, t)
    out.append(r)
    # 0-cv: grid on (C, w_sil) picked by nested CV on gold OOF, then global th + S6 alphas
    best = None
    for C in (1.0, 10.0):
        for w_sil in (0.15, 0.5):
            cfg = {"C": C, "w_sil": w_sil}
            fit = lambda A, B, W, C=C: models.fit_lr(A, B, W, C)  # noqa: E731
            P = models.oof_predict(fit, models.predict_lr, X, c.tr.Y, c.weights(w_sil), c.folds)
            e = models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, "global_s6")
            c.stash[f"arm0_grid_{C}_{w_sil}"] = {"micro": e["micro_f1"], "macro": e["macro_f1"]}
            key = (e["micro_f1"], e["macro_f1"])
            if best is None or key > best[0]:
                best = (key, cfg)
    cfg = best[1]
    for mode, nm, desc in (("global_s6", "arm0_cv_global_s6", "frozen bge-small LR + S6, CV-tuned global th and alphas"),
                           ("perclass_s6", "arm0_cv_perclass_s6", "frozen bge-small LR + S6, CV-tuned per-class th and alphas"),
                           ("perclass", "arm0_cv_perclass_nonames", "frozen bge-small LR, CV-tuned per-class th, no names gate"),
                           ("perclass_s6_all", "arm0_cv_perclass_s6_allrows", "per-class th tuned on all OOF rows (min support 10), alphas on gold OOF")):
        if mode == "perclass_s6_all":
            r, st = lr_pipeline(c, nm, desc, X, Xh, cfg, "perclass_s6", min_sup_th=10, th_all_rows=True)
        else:
            r, st = lr_pipeline(c, nm, desc, X, Xh, cfg, mode)
        time_arm(c, r, "bge-small", st["clfs"], Xh, st["tuned"])
        c.stash[nm] = st
        out.append(r)
    c.stash["arm0_cfg"] = cfg
    return out


def cv_select_C(c: Ctx, X: np.ndarray, w_sil: float) -> float:
    best = None
    for C in (1.0, 10.0):
        fit = lambda A, B, W, C=C: models.fit_lr(A, B, W, C)  # noqa: E731
        P = models.oof_predict(fit, models.predict_lr, X, c.tr.Y, c.weights(w_sil), c.folds)
        e = models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, "global_s6")
        if best is None or (e["micro_f1"], e["macro_f1"]) > best[0]:
            best = ((e["micro_f1"], e["macro_f1"]), C)
    return best[1]


def graph_feature_sets(c: Ctx, G: dict, model: str = "bge-small", pool_E: np.ndarray | None = None) -> dict:
    from sklearn.preprocessing import StandardScaler
    from bench import rco_graph

    n_tr = len(c.tr)
    m = len(G["pool_keys"])
    Mi, Mb = rco_graph.mean_matrix(G["imp"], m), rco_graph.mean_matrix(G["by"], m)
    pool_E = G["pool_E"] if pool_E is None else pool_E
    Ei, Eb = Mi @ pool_E, Mb @ pool_E
    cnt = np.log1p(np.array([[len(a), len(b)] for a, b in zip(G["imp"], G["by"])], dtype=np.float32))
    sc = StandardScaler().fit(c.tr.features["struct"])
    st = lambda S: (np.clip(sc.transform(S), -5, 5) * 0.2).astype(np.float32)  # noqa: E731
    hs, hf = len(c.held["heldout_structured"]), len(c.held["heldout_flat"])
    bounds = {"train": (0, n_tr), "heldout_structured": (n_tr, n_tr + hs), "heldout_flat": (n_tr + hs, n_tr + hs + hf)}
    def block(name: str):
        a, b = bounds[name]
        t = c.tr if name == "train" else c.held[name]
        E = c.E[model] if name == "train" else c.Eh[model][name]
        base = np.hstack([E, st(t.features["struct"]), t.aux]).astype(np.float32)
        graph = np.hstack([base, Ei[a:b], Eb[a:b], cnt[a:b]]).astype(np.float32)
        return base, graph
    sets = {"base": {}, "graph": {}}
    for name in bounds:
        sets["base"][name], sets["graph"][name] = block(name)
    sets["Mi"], sets["Mb"], sets["bounds"] = Mi, Mb, bounds
    return sets


def arm3(c: Ctx, only: set[str] | None = None) -> list[ArmResult]:
    """Code-trained embedder (CodeRankEmbed, embedded on the GPU host, loaded from the sha cache)."""
    tag = "coderank"
    f = Path(c.a.cache) / "emb" / f"{tag}.npz"
    if not f.exists():
        print("arm3 skipped: no", f)
        return []
    G = pickle.loads((Path(c.a.cache) / "graph_rco_v2.pkl").read_bytes())
    c.E[tag] = c.cache.embed(tag, c.tr.texts)
    c.Eh[tag] = {s: c.cache.embed(tag, t.texts) for s, t in c.held.items()}
    pool = c.cache.embed(tag, G["pool_text"])
    F = graph_feature_sets(c, G, tag, pool)
    cfg0 = c.stash["arm0_cfg"]
    out = []
    meta = json.loads((Path(c.a.cache) / "emb" / f"{tag}.meta.json").read_text()) if (Path(c.a.cache) / "emb" / f"{tag}.meta.json").exists() else {}

    def run(name, desc, X, Xh, extra_mb=0.0):
        if only is not None and name not in only:
            return
        cfg = dict(cfg0)
        cfg["C"] = cv_select_C(c, X, cfg0["w_sil"])
        r, st = lr_pipeline(c, name, desc, X, Xh, cfg, "global_s6")
        hm = models.lr_head_mb(st["clfs"])
        allh = np.vstack([Xh[s] for s in c.held])
        aux = np.vstack([c.held[s].aux for s in c.held])
        head = models.time_head(models.predict_lr, st["clfs"], allh, aux, st["tuned"])
        r.timing = {"cold_ms_per_file": None, "cached_ms_per_file": round(head, 3),
                    "embed_gpu_ms_per_file": meta.get("gpu_ms_per_text"), "note": "cold CPU embed not measured; GPU fp16 ms/text from the local GPU workstation run"}
        r.artifact_mb = round(meta.get("params_m", 137.0) * 4 + hm + extra_mb, 1)  # fp32 weights (+ bge-small when concatenated)
        r.notes["encoder_params_m"] = meta.get("params_m")
        r.notes["features"] = f"{X.shape[1]} dims"
        c.stash[name] = {k: v for k, v in st.items() if k != "clfs"}
        out.append(r)

    run("arm3a_coderank_lr", "frozen CodeRankEmbed (137M, MIT) self embedding, LR + S6", c.E[tag], c.Eh[tag])
    run("arm3b_coderank_graph", "CodeRankEmbed self + imported/importer neighbour means + struct + names (LR + S6)", F["graph"]["train"],
        {s: F["graph"][s] for s in c.held})
    cat = np.hstack([c.E["bge-small"], c.E[tag]])
    cath = {s: np.hstack([c.Eh["bge-small"][s], c.Eh[tag][s]]) for s in c.held}
    bge_mb = embed.model_mb("bge-small", c.cache_dir)
    run("arm3c_bge_plus_coderank", "bge-small + CodeRankEmbed concatenated self embeddings (LR + S6)", cat, cath, extra_mb=bge_mb)
    Fb = graph_feature_sets(c, G, "bge-small")
    d_cr = c.E[tag].shape[1]

    def combo(name: str) -> np.ndarray:
        cr = F["graph"][name]
        return np.hstack([Fb["graph"][name], cr[:, :d_cr], cr[:, -(2 * d_cr + 2):-2]]).astype(np.float32)

    run("arm3d_bge_coderank_graph", "bge-small + CodeRankEmbed self + both encoders' imported/importer neighbour means + struct + names (LR + S6)",
        combo("train"), {s: combo(s) for s in c.held}, extra_mb=bge_mb)
    return out


def arm4(c: Ctx) -> list[ArmResult]:
    """CPU students on static embeddings: model2vec StaticModelForClassification (BCE and focal) and
    an ASL-loss MLP head on frozen potion-base-32M embeddings. Same OOF-tune, score-once pipeline."""
    import time
    from bench import static_student as ss

    labels = c.tr.labels
    out = []
    w_sil = c.stash["arm0_cfg"]["w_sil"]
    w = c.weights(w_sil)
    texts_tr = np.array(c.tr.texts, dtype=object)
    texts_h = {s: np.array(c.held[s].texts, dtype=object) for s in c.held}
    Xp, Xph = c.E["potion32m"], c.Eh["potion32m"]
    specs = [
        ("arm4a_m2v_bce", "model2vec StaticModelForClassification (potion-base-32M, frozen embeddings, multilabel BCE head)", "m2v",
         lambda: ss.StaticStudent(labels, focal_gamma=0.0)),
        ("arm4b_m2v_focal", "model2vec StaticModelForClassification (potion-base-32M, frozen embeddings, focal gamma 2 head)", "m2v",
         lambda: ss.StaticStudent(labels, focal_gamma=2.0)),
        ("arm4c_potion_asl_head", "ASL-loss MLP head on frozen potion-base-32M embeddings", "asl",
         lambda: ss.AslHead(loss="asl")),
        ("arm4d_potion_bce_head", "BCE MLP head on frozen potion-base-32M embeddings (control for 4c)", "asl",
         lambda: ss.AslHead(loss="bce")),
    ]
    for name, desc, kind, mk in specs:
        X, Xh = (texts_tr, texts_h) if kind == "m2v" else (Xp, Xph)
        fit = lambda A, B, W, mk=mk: mk().fit(A, B, W)  # noqa: E731
        pred = lambda mdl, A: mdl.predict(A)  # noqa: E731
        t0 = time.perf_counter()
        P = models.oof_predict(fit, pred, X, c.tr.Y, w, c.folds)
        t = models.tune(P, c.tr.aux, c.tr.Y, c.gold, "global_s6")
        gold_tab = c.tr.take(np.where(c.gold)[0])
        r = ArmResult(name, desc)
        r.cv = {"gold_tuned_in_sample": core.evaluate(models.apply(t, P, c.tr.aux)[c.gold], gold_tab),
                "gold": models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, "global_s6"),
                "all_rows_oof_raw_th": core.evaluate(P >= t.th, c.tr)}
        mdl = mk().fit(X, c.tr.Y, w)
        Ph = {s: mdl.predict(Xh[s]) for s in Xh}
        r.heldout = c.score_heldout(t, Ph)
        r.notes = {"global_th": float(t.th[0]), "train_s_incl_cv": round(time.perf_counter() - t0, 1),
                   "nonzero_alpha": {labels[j]: float(a) for j, a in enumerate(t.alpha) if a > 0}}
        allt = np.concatenate([Xh[s] for s in c.held])
        aux = np.vstack([c.held[s].aux for s in c.held])
        best = 1e9
        for _ in range(3):
            s0 = time.perf_counter()
            models.apply(t, mdl.predict(allt), aux)
            best = min(best, time.perf_counter() - s0)
        ms = 1000 * best / len(allt)
        r.timing = {"cold_ms_per_file": round(ms, 3), "cached_ms_per_file": round(ms, 3),
                    "note": "static models embed on the fly; no encoder pass, so cold == cached"}
        r.artifact_mb = round(mdl.mb() + (0.0 if kind == "m2v" else 129.0), 1)
        if kind != "m2v":
            r.notes["artifact_note"] = "includes ~129 MB potion-base-32M fp32 vectors; MLP head alone is mb - 129"
        c.stash[name] = {"P_oof": P, "Ph": Ph, "tuned": t}
        out.append(r)
    return out


def arm2(c: Ctx) -> list[ArmResult]:
    """Self embedding + structural/names features, then + import-graph neighbour embeddings,
    then + second pass (neighbours' first-pass OOF probabilities), then LightGBM on the graph set."""
    G = pickle.loads((Path(c.a.cache) / "graph_rco_v2.pkl").read_bytes())
    F = graph_feature_sets(c, G)
    cfg0 = c.stash["arm0_cfg"]
    out = []

    def run(name, desc, key, head="lr", extra=None):
        Xtr = F[key]["train"] if extra is None else np.hstack([F[key]["train"], extra["train"]])
        Xh = {s: (F[key][s] if extra is None else np.hstack([F[key][s], extra[s]])) for s in c.held}
        cfg = dict(cfg0)
        if head == "lr":
            cfg["C"] = cv_select_C(c, Xtr, cfg0["w_sil"])
        r, st = lr_pipeline(c, name, desc, Xtr, Xh, cfg, "global_s6", head=head)
        hm = models.lgbm_head_mb(st["clfs"]) if head == "lgbm" else None
        time_arm(c, r, "bge-small", st["clfs"], Xh, st["tuned"], head_mb=hm)
        r.notes["features"] = f"{Xtr.shape[1]} dims"
        c.stash[name] = {k: v for k, v in st.items() if k != "clfs"}
        out.append(r)
        return r, st

    run("arm2a_lr_self_struct_names", "LR on self embedding + 57 structural feats + names scores (no graph)", "base")
    run("arm2b_lr_graph", "arm2a + mean imported-file embedding + mean importer-file embedding + degree (RCO directed import graph)", "graph")
    # second pass: neighbours' probabilities from the self-embedding LR, OOF for train repos
    X0, Xh0 = c.E["bge-small"], c.Eh["bge-small"]
    pool_E, keys = G["pool_E"], G["pool_keys"]
    fold_of_repo = {str(g): int(f) for g, f in zip(c.tr.groups, c.folds)}
    pool_fold = np.array([fold_of_repo.get(r, -1) for r, _ in keys])
    P1 = np.zeros((len(keys), len(c.tr.labels)), dtype=np.float32)
    w0 = c.weights(cfg0["w_sil"])
    for f in sorted(set(c.folds.tolist())):
        clfs = models.fit_lr(X0[c.folds != f], c.tr.Y[c.folds != f], w0[c.folds != f], cfg0["C"])
        sel = pool_fold == f
        if sel.any():
            P1[sel] = models.predict_lr(clfs, pool_E[sel])
    final = c.stash["arm0_cv_global_s6"]["clfs"]
    sel = pool_fold == -1
    P1[sel] = models.predict_lr(final, pool_E[sel])
    NI, NB = F["Mi"] @ P1, F["Mb"] @ P1
    ex = {s: np.hstack([NI[a:b], NB[a:b]]).astype(np.float32) for s, (a, b) in F["bounds"].items()}
    run("arm2c_lr_graph_pass2", "arm2b + mean first-pass OOF probabilities of imported / importer files", "graph", extra=ex)
    run("arm2d_lgbm_graph", "LightGBM per label on the arm2b feature set (graph embeddings + struct + names)", "graph", head="lgbm")
    return out


def audit_summary(c: Ctx, a: dict, Y: np.ndarray) -> dict:
    flagged = a["rows"]
    off = np.zeros(len(c.tr), dtype=bool)
    off[a["official_rows"]] = True
    pos_flag = (a["per_class"] & (Y == 1)).any(1)
    gold, silver = c.gold, ~c.gold
    by_repo: dict[str, int] = {}
    for g in c.tr.groups[flagged]:
        by_repo[str(g)] = by_repo.get(str(g), 0) + 1
    rate = {r: round(by_repo.get(r, 0) / int((c.tr.groups == r).sum()), 2) for r in sorted(set(c.tr.groups.tolist()))}
    return {
        "rows": len(c.tr), "flagged_rows_union_of_per_class": int(flagged.sum()), "flagged_pct": round(100 * float(flagged.mean()), 2),
        "flagged_rows_official_multilabel_call": int(off.sum()), "flagged_pct_official": round(100 * float(off.mean()), 2),
        "rows_with_suspect_false_label": int(pos_flag.sum()), "rows_with_suspect_missing_label": int((a["per_class"] & (Y == 0)).any(1).sum()),
        "flagged_gold": int((flagged & gold).sum()), "gold_rows": int(gold.sum()),
        "flagged_gold_pct": round(100 * float((flagged & gold).sum() / gold.sum()), 2),
        "flagged_silver": int((flagged & silver).sum()), "silver_rows": int(silver.sum()),
        "flagged_silver_pct": round(100 * float((flagged & silver).sum() / silver.sum()), 2),
        "per_class_issue_cells": int(a["per_class"].sum()),
        "top_concepts": a["concept_stats"][:15],
        "worst_repos_by_flag_rate": sorted(rate.items(), key=lambda kv: -kv[1])[:10],
        "gold_examples": [{"id": c.tr.ids[i], "labels": [c.tr.labels[j] for j in np.where(Y[i] == 1)[0]],
                           "suspect_false": [c.tr.labels[j] for j in np.where(a["per_class"][i] & (Y[i] == 1))[0]],
                           "suspect_missing": [c.tr.labels[j] for j in np.where(a["per_class"][i] & (Y[i] == 0))[0]]}
                          for i in np.where(flagged & gold)[0][:12]],
    }


def arm1(c: Ctx) -> list[ArmResult]:
    """cleanlab multi-label audit on train only. cleanlab needs calibrated probabilities, so the audit uses
    an unweighted-class LR (class_weight=balanced inflates probabilities). Primary: random 5-fold OOF
    (standard practice). Secondary: repo-grouped OOF (conservative, confounded by cross-repo shift)."""
    from bench import audit

    X, Xh = c.E["bge-small"], c.Eh["bge-small"]
    cfg = c.stash["arm0_cfg"]
    w0 = c.weights(cfg["w_sil"])
    fit_cal = lambda A, B, W: models.fit_lr(A, B, W, cfg["C"], cw=None)  # noqa: E731
    rand_folds = np.random.default_rng(0).integers(0, 5, len(c.tr)).astype(np.int32)
    P_r = models.oof_predict(fit_cal, models.predict_lr, X, c.tr.Y, w0, rand_folds)
    P_g = models.oof_predict(fit_cal, models.predict_lr, X, c.tr.Y, w0, c.folds)
    a_r = audit.find_issues(c.tr.Y, P_r, c.tr.labels)
    a_g = audit.find_issues(c.tr.Y, P_g, c.tr.labels)
    report = {"primary_random_5fold_oof": audit_summary(c, a_r, c.tr.Y), "secondary_repo_grouped_oof": audit_summary(c, a_g, c.tr.Y)}
    (c.out / "cleanlab_audit.json").write_text(json.dumps(report, indent=1))
    flagged = a_r["rows"]
    c.stash["flagged"] = flagged
    out = []
    for nm, desc, use, w in (
        ("arm1_cleanlab_drop", "arm0 CV global+S6, cleanlab-flagged train rows dropped (train side only)", ~flagged, w0),
        ("arm1_cleanlab_downweight", "arm0 CV global+S6, cleanlab-flagged train rows at 0.3x weight", None, np.where(flagged, 0.3 * w0, w0)),
    ):
        r, st = lr_pipeline(c, nm, desc, X, Xh, cfg, "global_s6", use=use, w_override=w)
        r.notes["flagged_rows"] = int(flagged.sum())
        time_arm(c, r, "bge-small", st["clfs"], Xh, st["tuned"])
        c.stash[nm] = st
        out.append(r)
    return out


def load_prior(c: Ctx) -> None:
    f = c.out / "results.json"
    if f.exists():
        for k, d in json.loads(f.read_text()).items():
            c.results[k] = ArmResult(**d)
    if (c.out / "stash.pkl").exists():
        c.stash.update(pickle.loads((c.out / "stash.pkl").read_bytes()))


def save(c: Ctx) -> None:
    rows = [r.row() for r in c.results.values()]
    (c.out / "results.json").write_text(json.dumps({k: r.__dict__ for k, r in c.results.items()}, indent=1, default=float))
    (c.out / "results.md").write_text(core.markdown_table(rows))
    (c.out / "stash.pkl").write_bytes(pickle.dumps({k: v for k, v in c.stash.items()}))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arms", default="names,arm0")
    a = ap.parse_args()
    c = Ctx(a)
    load_prior(c)
    todo = a.arms.split(",")
    if "names" in todo:
        c.results["names"] = arm_names(c)
    if "arm0" in todo:
        for r in arm0(c):
            c.results[r.arm] = r
    if "arm3" in todo:
        for r in arm3(c):
            c.results[r.arm] = r
    if "arm3d" in todo:
        for r in arm3(c, only={"arm3d_bge_coderank_graph"}):
            c.results[r.arm] = r
    if "arm4" in todo:
        for r in arm4(c):
            c.results[r.arm] = r
    if "arm2" in todo:
        for r in arm2(c):
            c.results[r.arm] = r
    if "arm1" in todo:
        for r in arm1(c):
            c.results[r.arm] = r
    save(c)
    print((c.out / "results.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
