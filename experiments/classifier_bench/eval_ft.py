#!/usr/bin/env python3
"""Phase 1.5 scoring of the fine-tuned runs, under the Phase 1 protocol.

Reads the per-fold probability files written by ft_train.py, then for every (model, loss, variant) combo:
  1. assemble out-of-fold probabilities for each saved epoch;
  2. pick the epoch by nested CV on the gold rows (train-only), exactly like the other arms pick C;
  3. tune one global threshold and the names gate (S6) on gold OOF, score both held-out splits once;
  4. bootstrap (repo-grouped, 1,000 resamples) every held-out number and its paired difference to
     arm3b_coderank_graph and arm0_frozen_repro.

  python eval_ft.py --pack PACK --cache CACHE --out OUT_P1 --ft-dir FT_RESULTS --tag coderank --save OUT_P15
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_phase1 as rp  # noqa: E402
from bench import boot, core, models  # noqa: E402
from bench.core import ArmResult  # noqa: E402


def assemble(ft: Path, combo: str, n: int, folds: np.ndarray, n_cls: int) -> tuple[dict, dict]:
    oof, held = {}, {}
    for f in range(5):
        z = np.load(ft / combo / f"{f}.npz")
        for k in z.files:
            if k.startswith("oof_e"):
                e = int(k[5:])
                oof.setdefault(e, np.zeros((n, n_cls), dtype=np.float32))[z[f"idx_e{e}"]] = z[k]
    z = np.load(ft / combo / "full.npz")
    for k in z.files:
        if k.startswith("hs_e") or k.startswith("hf_e"):
            held.setdefault(int(k[4:]), {})[k[:2]] = z[k]
    return oof, held


def frozen_decisions(c) -> dict:
    X, Xh = c.E["bge-small"], c.Eh["bge-small"]
    inner, val = c.tr.features["split"] != "val", c.tr.features["split"] == "val"
    w = c.weights(rp.FROZEN["w_sil"])
    Pv = models.predict_lr(models.fit_lr(X[inner], c.tr.Y[inner], w[inner], rp.FROZEN["C"]), X)
    th = np.full(len(c.tr.labels), rp.FROZEN["th"])
    t = models.Tuned(th, core.fit_soft_gate(Pv, c.tr.aux, c.tr.Y, val, th, min_sup=rp.FROZEN["min_sup"]), "frozen_val_s6")
    clfs = models.fit_lr(X, c.tr.Y, w, rp.FROZEN["C"])
    return {s: models.apply(t, models.predict_lr(clfs, Xh[s]), c.held[s].aux) for s in Xh}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ft-dir", required=True)
    ap.add_argument("--tag", default="coderank")
    ap.add_argument("--save", required=True)
    ap.add_argument("--combos", default="")
    a = ap.parse_args()
    c = rp.Ctx(a)
    rp.load_prior(c)
    save = Path(a.save)
    save.mkdir(parents=True, exist_ok=True)
    ft = Path(a.ft_dir)
    meta = json.loads((ft / "run_meta.json").read_text())
    n, L = len(c.tr), len(c.tr.labels)
    held_extra = {s: np.array([sum(1 for x in c.meta["held_rows"][i]["concepts"] if x not in c.tr.labels)
                               for i in c.held[s].features["row"]]) for s in c.held}
    ref = {"arm0_frozen_repro": frozen_decisions(c)}
    for name in ("arm3b_coderank_graph", "arm2b_lr_graph"):
        st = c.stash[name]
        ref[name] = {s: models.apply(st["tuned"], st["Ph"][s], c.held[s].aux) for s in c.held}
    for name, D in ref.items():
        print(name, {s: (core.evaluate(D[s], c.held[s])["micro_f1"], core.evaluate(D[s], c.held[s])["macro_f1"]) for s in D}, flush=True)
    combos = a.combos.split(",") if a.combos else sorted(p.name for p in ft.iterdir() if p.is_dir() and (p / "full.npz").exists()
                                                         and all((p / f"{f}.npz").exists() for f in range(5)))
    results, summary = {}, {}
    for combo in combos:
        oof, held = assemble(ft, combo, n, c.folds, L)
        cvs = {e: models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, "global_s6") for e, P in oof.items()}
        best = max(cvs, key=lambda e: (cvs[e]["micro_f1"], cvs[e]["macro_f1"]))
        for gate, mode in (("", "global_s6"), ("_nogate", "global")):
            P = oof[best]
            t = models.tune(P, c.tr.aux, c.tr.Y, c.gold, mode)
            r = ArmResult(f"ft_{combo}{gate}", f"LoRA fine-tuned {combo}, epoch {best}, global threshold {'+ names gate (S6)' if not gate else 'only'}")
            r.cv = {"gold": models.nested_cv_eval(P, c.tr.aux, c.tr, c.folds, c.gold, mode)}
            Ph = {"heldout_structured": held[best]["hs"], "heldout_flat": held[best]["hf"]}
            r.heldout = c.score_heldout(t, Ph)
            runs = {k: v for k, v in meta.items() if k.startswith(combo + "/")}
            r.timing = {"train_s_per_run": round(float(np.mean([v["train_s"] for v in runs.values()])), 1),
                        "train_s_total": round(float(sum(v["train_s"] for v in runs.values())), 1),
                        "train_peak_vram_mib": max(v["peak_vram_mib"] for v in runs.values())}
            r.notes = {"epoch": best, "cv_by_epoch": {str(e): [v["micro_f1"], v["macro_f1"]] for e, v in cvs.items()},
                       "global_th": float(np.median(t.th)), "lora_params_m": next(iter(runs.values()))["lora_params_m"]}
            results[r.arm] = r
            if gate:
                continue
            Dm = {s: models.apply(t, Ph[s], c.held[s].aux) for s in c.held}
            summary[r.arm] = {s: boot.summarize(Dm[s], {k: v[s] for k, v in ref.items()}, c.held[s].Y, held_extra[s], c.held[s].groups)
                              for s in c.held}
            print(r.arm, "epoch", best, {s: (r.heldout[s]["micro_f1"], r.heldout[s]["macro_f1"], r.heldout[s]["zero_f1_concepts"]) for s in r.heldout}, flush=True)
    refsum = {name: {s: boot.summarize(D[s], None, c.held[s].Y, held_extra[s], c.held[s].groups) for s in c.held} for name, D in ref.items()}
    (save / "results.json").write_text(json.dumps({k: v.__dict__ for k, v in results.items()}, indent=1, default=float))
    (save / "bootstrap.json").write_text(json.dumps({"arms": summary, "refs": refsum}, indent=1))
    (save / "results.md").write_text(core.markdown_table([r.row() for r in results.values()]))
    print((save / "results.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
