# Concept classifier benchmark

A deterministic benchmark for the multi-label concept classifier that tags a source file with
taxonomy concepts (for example `layer.cli`, `net.http`, `xcut.caching`). It exists to learn which
techniques improve a small, cheap classifier, so the winners can ship in RCO and be reused for
the office-functions classifier in the-mill. This is an experiment: nothing here is imported by the
product, and no corpus is committed.

Phase 1 results: see RESULTS_PHASE1.md. Raw outputs: results/phase1/.
Phase 1.5 (LoRA fine-tuning on a GPU host): RESULTS_PHASE1_5.md, results/phase15/.
Phase 2 (permissive public-repo mining): RESULTS_PHASE2.md, results/phase2/.
RCO 0.3.10 facts (frozen CodeRankEmbed + graph, sig/doc/externals/decorators): RESULTS_V0310.md, results/v0310/.

## Layout

| Path | Role |
|---|---|
| bench/core.py | dataset-agnostic core: Table, repo-grouped folds, metrics, threshold grids, soft gate |
| bench/models.py | LR and LightGBM heads, out-of-fold prediction, threshold tuning (global and per class) |
| bench/embed.py | sha-keyed embedding cache (bge-small via ONNX, potion-base-32M via model2vec, external GPU tags) |
| bench/rco_data.py | loads the data pack into Tables |
| bench/rco_graph.py | import / imported-by neighbour matrices for the graph features |
| bench/audit.py | cleanlab label-issue audit |
| bench/static_student.py | model2vec static student (BCE and focal) and ASL / BCE MLP heads |
| pack_rco_v2.py | assembles the data pack from the earlier silver-corpus experiment dirs |
| fetch_silver_clones.py | shallow-clones the pinned silver repos (needed only by the graph arms) |
| gpu_embed.py | embeds the pack texts with CodeRankEmbed on a GPU host, writes a cache npz |
| gpu_cpu_time.py | single-thread CPU ms per text for the same encoder |
| run_phase1.py | runs the arms (names, arm0 .. arm4) and writes results.json / results.md |
| finalize_phase1.py | folds GPU-host CPU timing and full artifact sizes into the results |
| export_ft_pack.py | exports the locked splits, labels and side features for fine-tuning (phase 1.5) |
| ft_train.py | LoRA trainer (bce_w, focal, asl losses; alone and graph variants), run on a GPU host |
| eval_ft.py | assembles out-of-fold predictions, picks the epoch by nested CV, scores held-out, bootstraps |
| ft_latency.py | merged-adapter GPU and one-thread CPU latency, adapter size |
| bench/boot.py | repo-grouped paired bootstrap for held-out micro and macro F1 |
| bench/mine_text.py | multi-language structured row text for mined repos (phase 2) |
| mine_select.py | GitHub search with SPDX license verification, pinned shas, held-out exclusion |
| mine_extract.py | shallow clone, row extraction, immediate clone deletion (GPU host or box) |
| mine_collect_texts.py | writes the distinct mined texts for GPU embedding |
| build_texts_v0310.py | rebuilds corpus and graph-pool texts with the RCO 0.3.10 facts (sig, doc, externals, decorators) |
| import_v0310_emb.py | seeds a cache dir so run_phase1.py scores the new CodeRankEmbed vectors unchanged |
| phase2.py | dedup, names + teacher agreement labelling, and the with / without mined-rows evaluation |

## Data pack (not committed)

A plain folder built by pack_rco_v2.py: train.jsonl (2,807 rows: 307 gold, 2,500 silver),
heldout.jsonl (225 rows: 116 heldout_structured, 109 heldout_flat), 57-dim structural features,
the 59-concept label space, and the silver item list for the graph arm. The held-out splits are
scored once per arm, after every choice (C, thresholds, gate strength) was made on train-only
out-of-fold predictions.

## Guardrails

1. Folds are grouped by repo, so a repository never straddles train and validation.
2. Tuning functions take an explicit gold-row mask and only see out-of-fold predictions.
3. Silver rows train at weight 0.15 (S6); they never count toward gold metrics.
4. Every arm reports one uniform row (ArmResult): CV, both held-out splits, latency, size.

## Reproduce

```
python -m venv venv   # then install what the bench imports: numpy, scikit-learn, lightgbm, cleanlab, fastembed, model2vec, torch
# GPU host: python gpu_embed.py --texts texts.jsonl --model nomic-ai/CodeRankEmbed --tag coderank --out OUT
#           python gpu_cpu_time.py --texts texts.jsonl --model nomic-ai/CodeRankEmbed > cpu_time.json
# copy OUT/coderank.npz (+ meta) into CACHE/emb/
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 TQDM_DISABLE=1
python run_phase1.py --pack PACK --cache CACHE --out OUT --arms names,arm0,arm2,arm1,arm3,arm3d,arm4
python finalize_phase1.py --out OUT --cache CACHE --cpu-json cpu_time.json --compact-to results/phase1
```

Runs use 2 CPU threads; only embedding with CodeRankEmbed needs a GPU.
Third-party repo text is never committed: the pack, the .npz embeddings and the .pkl stash stay local.
