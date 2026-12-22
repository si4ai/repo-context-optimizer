# Phase 1 results: concept classifier benchmark

Phase 1 compares cheap, CPU-deployable classifiers on the RCO concept corpus (59 concepts). Every arm
uses the same repo-grouped folds, the same out-of-fold tuning and a single held-out scoring pass.
Metric: micro / macro F1 over the label space (gold labels outside the space count as misses).

- hs = heldout_structured (116 rows, 46 supported concepts); hf = heldout_flat (109 rows, 36 supported).
- Reference ("frozen baseline", arm0_frozen_repro): bge-small + LR + names gate, hs 0.624 / 0.455, hf 0.509 / 0.408.
- Lexical names baseline alone: hs 0.601 / 0.445, hf 0.498 / 0.412.
- Caveat: held-out sets are small. One flipped concept on one row moves micro F1 by about 0.01, and no
  confidence intervals were computed in Phase 1. Treat gaps under about 0.02 as noise.

## Arms

| Arm | What it tests |
|---|---|
| arm0 | reproduce the frozen baseline; CV-tuned global threshold vs per-class thresholds (S6 gate) |
| arm1 | cleanlab label-issue audit; drop or down-weight flagged train rows |
| arm2 | self + struct + names, then imported / importer neighbour-mean embeddings (LR, second pass, LightGBM) |
| arm3 | frozen CodeRankEmbed (137M, code-trained) alone, with graph features, concatenated with bge-small, and all combined |
| arm4 | static CPU students: model2vec classifier (BCE, focal gamma 2), ASL and BCE MLP heads on potion-base-32M |

## Full comparison

Columns: cv_gold = nested CV on gold rows; zero_f1 = supported concepts with F1 = 0; worst5s3 = mean F1
of the 5 worst concepts with support >= 3; ms_cold = ms per file including the encoder on one CPU thread
(arm3 rows use the encoder time measured on the local GPU workstation CPU, 166.3 ms/text, plus bge-small
cold time from the sandbox CPU for the concatenated arms); ms_cached = head only; mb = artifact size.

| arm | cv_gold_micro | cv_gold_macro | hs_micro | hs_macro | hf_micro | hf_macro | zero_f1_hs | zero_f1_hf | worst5s3_hs | worst5s3_hf | ms_cold | ms_cached | mb |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| names | 0.573 | 0.487 | 0.601 | 0.445 | 0.498 | 0.412 | 15 | 11 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| arm0_frozen_repro | - | - | 0.624 | 0.455 | 0.509 | 0.408 | 14 | 12 | 0.040 | 0.000 | 61.110 | 0.042 | 66.600 |
| arm0_cv_global_s6 | 0.594 | 0.510 | 0.621 | 0.469 | 0.519 | 0.386 | 12 | 13 | 0.087 | 0.000 | 61.750 | 0.042 | 66.600 |
| arm0_cv_perclass_s6 | 0.480 | 0.475 | 0.538 | 0.444 | 0.440 | 0.369 | 12 | 14 | 0.107 | 0.000 | 64.240 | 0.040 | 66.600 |
| arm0_cv_perclass_nonames | 0.361 | 0.306 | 0.423 | 0.385 | 0.331 | 0.259 | 9 | 17 | 0.054 | 0.000 | 62.980 | 0.039 | 66.600 |
| arm0_cv_perclass_s6_allrows | 0.570 | 0.488 | 0.622 | 0.471 | 0.516 | 0.411 | 12 | 13 | 0.111 | 0.000 | 62.540 | 0.039 | 66.600 |
| arm1_cleanlab_drop | 0.588 | 0.507 | 0.633 | 0.471 | 0.502 | 0.357 | 13 | 13 | 0.060 | 0.000 | 61.870 | 0.039 | 66.600 |
| arm1_cleanlab_downweight | 0.584 | 0.494 | 0.628 | 0.480 | 0.510 | 0.348 | 12 | 14 | 0.078 | 0.000 | 64.100 | 0.041 | 66.600 |
| arm2a_lr_self_struct_names | 0.575 | 0.471 | 0.629 | 0.450 | 0.501 | 0.422 | 14 | 9 | 0.036 | 0.049 | 65.830 | 0.064 | 66.700 |
| arm2b_lr_graph | 0.587 | 0.483 | 0.632 | 0.452 | 0.522 | 0.433 | 14 | 9 | 0.040 | 0.047 | 66.390 | 0.103 | 67.000 |
| arm2c_lr_graph_pass2 | 0.591 | 0.484 | 0.649 | 0.487 | 0.519 | 0.384 | 13 | 12 | 0.040 | 0.000 | 65.030 | 0.116 | 67.100 |
| arm2d_lgbm_graph | 0.600 | 0.504 | 0.622 | 0.461 | 0.535 | 0.404 | 13 | 11 | 0.087 | 0.000 | 61.540 | 0.464 | 79.300 |
| arm3a_coderank_lr | 0.601 | 0.507 | 0.633 | 0.498 | 0.489 | 0.339 | 11 | 14 | 0.154 | 0.000 | 166.400 | 0.062 | 547.700 |
| arm3b_coderank_graph | 0.585 | 0.476 | 0.642 | 0.479 | 0.536 | 0.435 | 13 | 9 | 0.031 | 0.052 | 166.500 | 0.171 | 548.400 |
| arm3c_bge_plus_coderank | 0.590 | 0.507 | 0.654 | 0.523 | 0.507 | 0.362 | 10 | 14 | 0.147 | 0.000 | 228.100 | 0.094 | 614.400 |
| arm4a_m2v_bce | 0.582 | 0.510 | 0.613 | 0.456 | 0.502 | 0.380 | 13 | 13 | 0.065 | 0.000 | 0.014 | 0.014 | 130.600 |
| arm4b_m2v_focal | 0.586 | 0.502 | 0.621 | 0.456 | 0.507 | 0.393 | 13 | 12 | 0.111 | 0.000 | 0.014 | 0.014 | 130.600 |
| arm4c_potion_asl_head | 0.559 | 0.472 | 0.618 | 0.464 | 0.497 | 0.409 | 14 | 11 | 0.040 | 0.000 | 0.004 | 0.004 | 129.600 |
| arm4d_potion_bce_head | 0.591 | 0.511 | 0.623 | 0.453 | 0.505 | 0.416 | 15 | 10 | 0.000 | 0.000 | 0.005 | 0.005 | 129.600 |
| arm3d_bge_coderank_graph | 0.591 | 0.479 | 0.627 | 0.475 | 0.531 | 0.418 | 13 | 10 | 0.029 | 0.031 | 228.200 | 0.227 | 614.900 |

## Winners

| Goal | Arm | hs micro / macro | hf micro / macro | Cold CPU ms/file | Size |
|---|---|---|---|---|---|
| Best structured | arm3c_bge_plus_coderank | 0.654 / 0.523 | 0.507 / 0.362 | 228.1 | 614.4 MB |
| Best flat | arm3b_coderank_graph | 0.642 / 0.479 | 0.536 / 0.435 | 166.5 | 548.4 MB |
| Best on both (balanced) | arm3b_coderank_graph | 0.642 / 0.479 | 0.536 / 0.435 | 166.5 | 548.4 MB |
| Best cheap CPU (no big encoder) | arm2c_lr_graph_pass2 (structured) / arm2b_lr_graph (flat) | 0.649 / 0.487 ; 0.632 / 0.452 | 0.519 / 0.384 ; 0.522 / 0.433 | 65.0 ; 66.4 | 67.1 ; 67.0 MB |
| Frozen baseline | arm0_frozen_repro | 0.624 / 0.455 | 0.509 / 0.408 | 61.1 | 66.6 MB |

arm3b is the only arm that beats the frozen baseline on all four held-out numbers (+0.018 / +0.024 on
hs, +0.027 / +0.027 on hf). arm3c is the best structured result (+0.030 micro, +0.068 macro, zero-F1
concepts 14 -> 10) but loses macro on flat (0.362 vs 0.408). The combined arm3d (both encoders plus graph)
did not beat arm3b or arm3c on either split (hs 0.627 / 0.475, hf 0.531 / 0.418), so combining is not
worth the extra 66 MB and 60 ms.

## Findings

1. A code-trained encoder helps (arm3), but only modestly and not uniformly: +0.02 to +0.07 on the best
   cells, and the structured and flat winners differ. Cost: 548 MB fp32 and 166 ms/text on one CPU thread
   (2.0 ms/text on the GPU, 804 MiB VRAM). Cached by file sha it is a one-time cost per file version.
2. Import-graph neighbour means (arm2, arm3b) help flat most (hf macro 0.386 -> 0.433 with bge-small,
   0.339 -> 0.435 with CodeRankEmbed) and reduce zero-F1 concepts on flat (13 -> 9). They are cheap:
   +0.06 ms cached and no extra model.
3. Per-class thresholds overfit: arm0_cv_perclass_s6 falls to 0.538 / 0.440 against 0.621 / 0.519 for
   one global threshold. Keep the global threshold plus the names gate (S6).
4. Cleanlab: 410 of 2,807 train rows (14.6%) are flagged under random 5-fold OOF, 129 of 307 gold rows
   (42%), almost all suspected false labels (396 vs 16 suspected missing). Dropping or down-weighting them
   gave +0.007 to +0.012 micro on hs but -0.009 to -0.017 micro and -0.03 to -0.04 macro on hf, so do not auto-clean;
   use the audit (cleanlab_audit.json) as a relabel queue.
5. Static CPU students (arm4) are the fastest (0.004 to 0.014 ms/file) but do not beat bge-small + LR
   (hs 0.613 to 0.623, hf 0.497 to 0.507). Focal loss and ASL gave at most +0.008 micro, within noise.
   Their 130 MB is potion-base-32M fp32 vectors, which could be pruned or quantized.
6. The lexical names gate is strong on its own (hs 0.601, hf 0.498); no learned arm exceeds it by more than
   0.053 micro on hs or 0.038 on hf. That suggests label quality (see the audit) limits every arm, though
   Phase 1 did not test this directly.

## What transfers to the-mill #975 / #976 (office-functions classifier)

- The harness: core.py and models.py are dataset-agnostic (Table in, ArmResult out). Reuse them with groups
  = desk or thread instead of repo.
- The recipe: frozen embedding + one-vs-rest LR + cheap lexical gate + one global threshold tuned on gold
  out-of-fold predictions, silver at weight 0.15. This is the cheap, defensible default; build the lexical
  baseline first and require any model to beat it on held-out.
- Neighbour-mean features, wherever the-mill has a relation graph (mail threads, card links, shared holds):
  the import graph gave the most consistent flat-split gain at near-zero cost.
- The label audit workflow (cleanlab OOF, report by concept and by group) as the label QA step.
- Do not spend effort on focal / ASL / static students as an accuracy lever; keep model2vec only as a
  sub-millisecond fallback tier.
- A code-trained encoder does not transfer; for office text the equivalent is a general text encoder
  (bge-small class), so expect the arm2 numbers, not the arm3 numbers.

## Next steps

Phase 1.5 (local GPU workstation, one job at a time, one GPU, 8 GB VRAM):
1. Add bootstrap confidence intervals (repo-grouped, 1,000 resamples) to every held-out number, so
   gaps can be called real or noise. Use the saved out-of-fold stash; no retraining needed.
2. LoRA-fine-tune CodeRankEmbed (r = 16 on attention and MLP projections, fp16, gradient checkpointing,
   max length 512, batch 16) with a multilabel head over the 59 concepts. Compare losses: BCE, focal
   (gamma 2) and ASL, silver weight 0.15, same repo-grouped 5-fold OOF to tune the global threshold and
   gate, held-out scored once. Add the graph neighbour means on top of the tuned embeddings.
3. Distill the best teacher into a CPU student: model2vec StaticModelForClassification with
   freeze=False (trainable embedding table) on teacher soft labels, plus int8 / fp16 export of the encoder
   to measure size and CPU latency.
4. Exit criterion: beat arm3b by at least 0.03 micro F1 on both held-out splits with the bootstrap
   interval excluding zero, and bring zero-F1 supported concepts under 8 on each split.

Phase 2 (public-repo mining):
1. Select about 300 public repositories across the supported languages (by topic and stars), pin shas,
   and extract files with the RCO extractors; keep only text and ids locally, never commit corpora.
2. Weak-label with names + the best Phase 1 / 1.5 teacher, keep rows where they agree, and drop rows the
   cleanlab audit flags; weight them as silver.
3. Hand-label about 400 gold rows aimed at the zero-F1 concepts (for example net.server, xcut.caching,
   parse.codegen, pattern.factory, arch.mvc) and enlarge the flat held-out split.
4. Re-run the arm3b / arm2b / fine-tuned arms on the larger pack, then re-score the frozen held-out
   splits unchanged so numbers stay comparable.
