#!/usr/bin/env python3
"""Phase 2 steps 3 and 4: dedup, weak-label by agreement, select, and measure the effect on the locked splits.

  python phase2.py label --pack PACK --cache CACHE --out OUT_P1 --rows ROWS_DIR --work WORK_DIR --compact-to results/phase2
  python phase2.py eval  --pack PACK --cache CACHE --out OUT_P1 --work WORK_DIR --compact-to results/phase2

label: drops exact and near duplicates (against the whole train and held-out corpus and within the mined rows), trains
a teacher (frozen CodeRankEmbed + names + import-graph neighbours, no struct block, LR + S6) on the original train
rows only, and keeps a mined row only when the lexical names rule (score >= 0.3) and the teacher (score >= the
CV-tuned global threshold) agree on at least one under-represented concept. The kept labels are the agreed ones.
eval: re-runs a CodeRankEmbed arm and a bge-small arm on [self, names, neighbour means] with and without the mined
rows (weight 0.15, like the other silver rows), tuned on the same gold out-of-fold rows, scored on the same
held-out splits, with repo-grouped paired bootstrap intervals.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_phase1 as rp  # noqa: E402
from bench import boot, core, embed, models, rco_graph  # noqa: E402
from bench.core import ArmResult  # noqa: E402

C_LR = 10.0
W_MINED = 0.15
CAP_CONCEPT, CAP_REPO, LANG_SHARE = 120, 30, 0.5
SHINGLE, PERMS = 3, 64


def load_rows(rows_dir: Path) -> tuple[list[dict], list[dict], list[str]]:
    repos, rows, pool = [], [], []
    for f in sorted(rows_dir.glob("*.json")):
        d = json.loads(f.read_text())
        base = len(pool)
        pool += d["pool"]
        for r in d["rows"]:
            r["repo"] = d["repo"]
            r["imp"] = [base + i for i in r["imp"]]
            r["by"] = [base + i for i in r["by"]]
            rows.append(r)
        repos.append({k: d[k] for k in ("repo", "sha", "license", "language", "targets", "stars", "n_code_files")} | {"rows_extracted": len(d["rows"])})
    return repos, rows, pool


def minhash(texts: list[str]) -> np.ndarray:
    rng = np.random.default_rng(7)
    a = rng.integers(1, 2**31 - 1, PERMS, dtype=np.int64)
    b = rng.integers(0, 2**31 - 1, PERMS, dtype=np.int64)
    out = np.zeros((len(texts), PERMS), dtype=np.int64)
    for i, t in enumerate(texts):
        tok = t.lower().split()
        sh = {zlib.crc32(" ".join(tok[k:k + SHINGLE]).encode()) for k in range(max(1, len(tok) - SHINGLE + 1))}
        h = np.fromiter(sh, dtype=np.int64)
        out[i] = ((a[:, None] * h[None, :] + b[:, None]) % (2**31 - 1)).min(1)
    return out


def near_dup(A: np.ndarray, B: np.ndarray, th: float, chunk: int = 128) -> np.ndarray:
    """Boolean per row of A: estimated jaccard >= th with any row of B."""
    hit = np.zeros(len(A), dtype=bool)
    for s in range(0, len(A), chunk):
        sim = (A[s:s + chunk, None, :] == B[None, :, :]).mean(2)
        hit[s:s + chunk] = (sim >= th).any(1)
    return hit


def dedup(rows: list[dict], ref_texts: list[str], stats: dict) -> list[dict]:
    seen_blob, seen_text, out = set(), set(), []
    ref_exact = {" ".join(t.lower().split()) for t in ref_texts}
    for r in rows:
        norm = " ".join(r["text"].lower().split())
        if r["blob"] in seen_blob:
            stats["dup_blob"] += 1
        elif norm in seen_text or norm in ref_exact:
            stats["dup_text"] += 1
        elif not r["text"].split("docs:")[0].count(",") and not r["text"].rsplit("docs:", 1)[-1].strip() and "definitions: \n" in r["text"] + "\n":
            stats["empty"] += 1
        else:
            seen_blob.add(r["blob"])
            seen_text.add(norm)
            out.append(r)
    Hm = minhash([r["text"] for r in out])
    Hr = minhash(ref_texts)
    ref_hit = near_dup(Hm, Hr, 0.85)
    stats["near_dup_vs_corpus"] = int(ref_hit.sum())
    keep, kept_idx = [], []
    for i in np.where(~ref_hit)[0]:
        if kept_idx and near_dup(Hm[i:i + 1], Hm[kept_idx], 0.9)[0]:
            stats["near_dup_within_mined"] += 1
            continue
        kept_idx.append(int(i))
        keep.append(out[i])
    return keep


def mined_matrix(c: rp.Ctx, model: str, rows: list[dict], pool: list[str]) -> np.ndarray:
    """[self, names, imported mean, importer mean, log counts] for mined rows (no struct block)."""
    idx = {l: j for j, l in enumerate(c.tr.labels)}
    aux = np.zeros((len(rows), len(idx)), dtype=np.float32)
    for i, r in enumerate(rows):
        for k, v in r["names"].items():
            if k in idx:
                aux[i, idx[k]] = v
    E = c.cache.embed(model, [r["text"] for r in rows])
    PE = c.cache.embed(model, pool) if pool else np.zeros((0, E.shape[1]), dtype=np.float32)
    m = len(pool)
    Mi, Mb = rco_graph.mean_matrix([r["imp"] for r in rows], m), rco_graph.mean_matrix([r["by"] for r in rows], m)
    cnt = np.log1p(np.array([[len(r["imp"]), len(r["by"])] for r in rows], dtype=np.float32))
    return np.hstack([E, aux, Mi @ PE, Mb @ PE, cnt]).astype(np.float32), aux


def corpus_matrices(c: rp.Ctx, model: str) -> tuple[np.ndarray, dict]:
    G = pickle.loads((Path(c.a.cache) / "graph_rco_v2.pkl").read_bytes())
    if model == "coderank":
        c.E[model] = c.cache.embed(model, c.tr.texts)
        c.Eh[model] = {s: c.cache.embed(model, t.texts) for s, t in c.held.items()}
        pool = c.cache.embed(model, G["pool_text"])
    else:
        pool = None
    F = rp.graph_feature_sets(c, G, model, pool)
    d = c.E[model].shape[1]
    drop = lambda X: np.hstack([X[:, :d], X[:, d + 57:]]).astype(np.float32)  # noqa: E731
    return drop(F["graph"]["train"]), {s: drop(F["graph"][s]) for s in c.held}


def oof_extra(X, Y, w, folds, Xm, Ym, wm):
    P = np.zeros(Y.shape, dtype=np.float32)
    for f in sorted(set(folds.tolist())):
        tr, te = folds != f, folds == f
        A = np.vstack([X[tr], Xm]) if len(Xm) else X[tr]
        B = np.vstack([Y[tr], Ym]) if len(Xm) else Y[tr]
        W = np.concatenate([w[tr], wm]) if len(Xm) else w[tr]
        P[te] = models.predict_lr(models.fit_lr(A, B, W, C_LR), X[te])
    return P


def run_arm(c, name, desc, X, Xh, Xm=None, Ym=None):
    Xm = np.zeros((0, X.shape[1]), dtype=np.float32) if Xm is None else Xm
    Ym = np.zeros((0, Y_dim(c)), dtype=np.int8) if Ym is None else Ym
    w = c.weights(rp.FROZEN["w_sil"])
    wm = np.full(len(Xm), W_MINED)
    P = oof_extra(X, c.tr.Y, w, c.folds, Xm, Ym, wm)
    t = models.tune(P, c.tr.aux, c.tr.Y, c.gold, "global_s6")
    r = ArmResult(name, desc)
    r.cv = {"gold": models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, "global_s6")}
    clfs = models.fit_lr(np.vstack([X, Xm]), np.vstack([c.tr.Y, Ym]), np.concatenate([w, wm]), C_LR)
    Ph = {s: models.predict_lr(clfs, Xh[s]) for s in Xh}
    r.heldout = c.score_heldout(t, Ph)
    r.notes = {"C": C_LR, "mined_rows": int(len(Xm)), "w_mined": W_MINED, "global_th": float(np.median(t.th))}
    D = {s: models.apply(t, Ph[s], c.held[s].aux) for s in Ph}
    return r, {"P": P, "Ph": Ph, "t": t, "D": D}


def Y_dim(c) -> int:
    return len(c.tr.labels)


def zero_f1_targets(out_p1: Path) -> list[str]:
    res = json.loads((out_p1 / "results.json").read_text())
    z = set()
    for arm in ("arm3b_coderank_graph", "arm0_frozen_repro"):
        for s in ("heldout_structured", "heldout_flat"):
            z |= {k for k, v in res[arm]["heldout"][s]["per_concept"].items() if v["support"] > 0 and v["f1"] == 0}
    return sorted(z)


def cmd_label(a) -> None:
    c = rp.Ctx(a)
    rp.load_prior(c)
    work = Path(a.work)
    (work / "mined_pack").mkdir(parents=True, exist_ok=True)
    repos, rows, pool = load_rows(Path(a.rows))
    stats = Counter()
    stats["rows_extracted"] = len(rows)
    ref_texts = list(c.tr.texts) + [x for t in c.held.values() for x in t.texts]
    known = {g.lower() for g in set(c.tr.groups.tolist()) | {g for t in c.held.values() for g in t.groups.tolist()}}
    assert not any(r["repo"].lower() in known or r["repo"].lower().split("/")[-1] in known for r in rows), "mined repo overlaps the corpus"
    rows = dedup(rows, ref_texts, stats)
    stats["rows_after_dedup"] = len(rows)
    X, Xh = corpus_matrices(c, "coderank")
    Xm, aux_m = mined_matrix(c, "coderank", rows, pool)
    w = c.weights(rp.FROZEN["w_sil"])
    r0, st0 = run_arm(c, "teacher_coderank_graph_nostruct", "CodeRankEmbed self + names + neighbour means (no struct), LR + S6, train rows only", X, Xh)
    pickle.dump({"arm": r0, "P": st0["P"], "Ph": st0["Ph"]}, (work / "teacher_cache.pkl").open("wb"))
    th = float(np.median(st0["t"].th))
    clfs = models.fit_lr(X, c.tr.Y, w, C_LR)
    Pm = models.predict_lr(clfs, Xm)
    names_pos = aux_m >= core.NAMES_TH
    teach_pos = Pm >= th
    agree = names_pos & teach_pos
    targets = zero_f1_targets(Path(a.out))
    tj = [c.tr.labels.index(t) for t in targets]
    lang_of = [r["lang"] for r in rows]
    chosen: dict[int, None] = {}
    per_repo, quota = Counter(), {}
    kept_by = Counter()
    for j in tj:
        cand = [i for i in np.where(agree[:, j])[0]]
        by_repo = defaultdict(list)
        for i in sorted(cand, key=lambda i: -Pm[i, j]):
            by_repo[rows[i]["repo"]].append(i)
        order, rnd = [], 0
        while len(order) < len(cand):
            for rp_ in sorted(by_repo):
                if rnd < len(by_repo[rp_]):
                    order.append(by_repo[rp_][rnd])
            rnd += 1
        lang_n, taken = Counter(), 0
        for i in order:
            if taken >= CAP_CONCEPT:
                break
            if i in chosen:
                taken += 1
                continue
            if per_repo[rows[i]["repo"]] >= CAP_REPO or lang_n[lang_of[i]] >= max(1, int(LANG_SHARE * CAP_CONCEPT)):
                continue
            chosen[i] = None
            per_repo[rows[i]["repo"]] += 1
            lang_n[lang_of[i]] += 1
            taken += 1
    keep = sorted(chosen)
    Y_new = agree[keep].astype(np.int8)
    stats["rows_kept"] = len(keep)
    lab = c.tr.labels
    per_concept = {}
    for j, l in enumerate(lab):
        per_concept[l] = {"names_pos": int(names_pos[:, j].sum()), "teacher_pos": int(teach_pos[:, j].sum()), "agreed": int(agree[:, j].sum()),
                          "kept": int(Y_new[:, j].sum()), "gold_train": int(c.tr.Y[c.gold][:, j].sum()),
                          "silver_train": int(c.tr.Y[~c.gold][:, j].sum()), "heldout_support": int(sum(t.Y[:, j].sum() for t in c.held.values())),
                          "target_zero_f1": l in targets}
    kept_rows = [rows[i] | {"concepts": [lab[j] for j in np.where(Y_new[n])[0]], "teacher": {lab[j]: round(float(Pm[i, j]), 3) for j in np.where(Y_new[n])[0]}}
                 for n, i in enumerate(keep)]
    with (work / "mined_pack" / "rows.jsonl").open("w") as f:
        for r in kept_rows:
            f.write(json.dumps(r) + "\n")
    (work / "mined_pack" / "pool.json").write_text(json.dumps(pool))
    contrib = Counter(r["repo"] for r in kept_rows)
    used = [r | {"rows_kept": contrib[r["repo"]]} for r in repos if contrib[r["repo"]]]
    by_lang_rows = Counter(r["lang"] for r in kept_rows)
    out = {
        "repos_selected": len(repos), "repos_contributing": len(used),
        "licenses_selected": dict(Counter(r["license"] for r in repos)), "licenses_contributing": dict(Counter(r["license"] for r in used)),
        "languages_contributing_repos": dict(Counter(r["language"] for r in used)), "languages_kept_rows": dict(by_lang_rows),
        "dedup": {k: int(v) for k, v in stats.items()}, "targets_zero_f1": targets, "agreement_rule": f"names >= {core.NAMES_TH} and teacher >= {th:.3f}",
        "caps": {"per_concept": CAP_CONCEPT, "per_repo": CAP_REPO, "language_share": LANG_SHARE},
        "teacher_heldout": {s: {k: r0.heldout[s][k] for k in ("micro_f1", "macro_f1", "zero_f1_concepts")} for s in r0.heldout},
        "per_concept": per_concept,
        "rows_added_for_zero_f1_concepts": {t: per_concept[t]["kept"] for t in targets},
    }
    comp = Path(a.compact_to)
    comp.mkdir(parents=True, exist_ok=True)
    (comp / "mining_stats.json").write_text(json.dumps(out, indent=1))
    (comp / "manifest_mined_used.json").write_text(json.dumps([{k: u[k] for k in ("repo", "sha", "license", "language", "stars", "rows_kept")} | {"url": "https://github.com/" + u["repo"]} for u in used], indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "per_concept"}, indent=1))


def cmd_eval(a) -> None:
    c = rp.Ctx(a)
    rp.load_prior(c)
    work = Path(a.work)
    rows = [json.loads(line) for line in (work / "mined_pack" / "rows.jsonl").read_text().splitlines()]
    pool = json.loads((work / "mined_pack" / "pool.json").read_text())
    assert not ({r["repo"] for r in rows} & set(c.tr.groups.tolist()) | {g for t in c.held.values() for g in t.groups.tolist()} & {r["repo"] for r in rows})
    idx = {l: j for j, l in enumerate(c.tr.labels)}
    Ym = np.zeros((len(rows), len(idx)), dtype=np.int8)
    for i, r in enumerate(rows):
        for k in r["concepts"]:
            Ym[i, idx[k]] = 1
    held_extra = {s: np.array([sum(1 for x in c.meta["held_rows"][i]["concepts"] if x not in c.tr.labels) for i in c.held[s].features["row"]]) for s in c.held}
    results, runs = {}, {}
    for model, tag in [m for m in (("coderank", "coderank"), ("bge-small", "bge")) if m[0] in a.models.split(",")]:
        X, Xh = corpus_matrices(c, model)
        Xm, _ = mined_matrix(c, model, rows, pool)
        base = f"{tag}_graph_nostruct"
        r0, s0 = run_arm(c, base, f"{model} self + names + neighbour means (no struct), LR + S6, original train rows", X, Xh)
        r1, s1 = run_arm(c, base + "_plus_mined", f"{base} plus {len(rows)} mined silver rows at weight {W_MINED}", X, Xh, Xm, Ym)
        for r, s in ((r0, s0), (r1, s1)):
            results[r.arm] = r
            runs[r.arm] = s
    out = {"arms": {k: v.__dict__ for k, v in results.items()}, "bootstrap": {}}
    for tag in [t for t in ("coderank", "bge") if any(k.startswith(t) for k in results)]:
        b, m = f"{tag}_graph_nostruct", f"{tag}_graph_nostruct_plus_mined"
        out["bootstrap"][m] = {s: boot.summarize(runs[m]["D"][s], {b: runs[b]["D"][s]}, c.held[s].Y, held_extra[s], c.held[s].groups) for s in c.held}
        out["bootstrap"][b] = {s: boot.summarize(runs[b]["D"][s], None, c.held[s].Y, held_extra[s], c.held[s].groups) for s in c.held}
    comp = Path(a.compact_to)
    comp.mkdir(parents=True, exist_ok=True)
    sfx = "" if a.w_mined == 0.15 and a.models == "coderank,bge-small" else f"_w{a.w_mined}_{a.models.replace(',', '+')}"
    for k, v in out["arms"].items():
        for s in v["heldout"]:
            v["heldout"][s]["per_concept"] = {t: x for t, x in v["heldout"][s]["per_concept"].items() if x["f1"] == 0 or x["support"] >= 3}
    (comp / f"eval_mined{sfx}.json").write_text(json.dumps(out, indent=1, default=float))
    (comp / f"eval_mined{sfx}.md").write_text(core.markdown_table([r.row() for r in results.values()]))
    print((comp / f"eval_mined{sfx}.md").read_text())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("label", "eval"))
    ap.add_argument("--pack", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--rows")
    ap.add_argument("--w-mined", type=float, default=W_MINED)
    ap.add_argument("--models", default="coderank,bge-small")
    ap.add_argument("--compact-to", required=True)
    a = ap.parse_args()
    globals()["W_MINED"] = a.w_mined
    {"label": cmd_label, "eval": cmd_eval}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
