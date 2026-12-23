# Phase 1.5 results: LoRA fine-tuning of CodeRankEmbed with class-imbalance-aware losses

Branch exp/classifier-benchmark. Code: export_ft_pack.py (locked splits and side features), ft_train.py (trainer), eval_ft.py (nested-CV epoch
choice, held-out scoring once, bootstrap), ft_latency.py. Compact outputs are in results/phase15/. Training ran on the local GPU workstation
(one 8 GB RTX 3070); scoring ran on the shared box.

## Protocol

- Data and splits are the locked Phase 1 ones: 2,807 training rows (307 gold, 2,500 silver at weight 0.15), 59 concepts, the same repo-grouped
  5-fold assignment (core.grouped_folds, seed 0), held-out heldout_structured (116 rows) and heldout_flat (109 rows) scored once.
- Encoder: CodeRankEmbed with LoRA (rank 16, alpha 32, on Wqkv, out_proj, fc11, fc12 and fc2; 3.1 M trainable parameters), CLS pooling, fp16 autocast,
  gradient checkpointing, batch 16, max length 512, 6 epochs, lr 2e-4 for the adapter and 3e-3 for the head. The head is a linear layer on the
  normalised embedding (x8), bias initialised to the log prior. Out-of-fold predictions are saved at epochs 2, 4 and 6.
- Losses: bce_w (positive weight clamp(sqrt(neg/pos), 1, 10)), focal (gamma 2) and asl (gamma+ 1, gamma- 4, clip 0.05).
- Variants: alone = head on the fine-tuned embedding only. graph = head on [fine-tuned embedding, struct (57), names (59), frozen imported and
  importer neighbour means (768 each), log counts]; the same shape as arm3b, but the self embedding is trained jointly with the head, so out-of-fold
  predictions stay honest (no stacking on in-fold embeddings).
- Decision: one global threshold plus the S6 soft names gate, tuned on gold out-of-fold rows; epoch chosen by nested CV on gold, never on held-out.
  The no-gate variants are in results/phase15/results.md (all worse).
- Reference rows are recomputed by the same code and match Phase 1 exactly: arm0 0.624 / 0.455 and 0.509 / 0.408; arm3b 0.642 / 0.479 and 0.536 / 0.435.

## Held-out results

Micro [95% CI] / macro [95% CI] from 1,000 repo-grouped bootstrap resamples (same resample for every arm). Epoch is the nested-CV choice.

| arm | epoch | cv gold micro / macro | structured micro / macro | flat micro / macro | zero-f1 structured | zero-f1 flat |
|---|---|---|---|---|---|---|
| frozen, Phase 1 | - | - | 0.624 [0.567, 0.691] / 0.455 [0.385, 0.533] | 0.509 [0.413, 0.607] / 0.408 [0.291, 0.450] | - | - |
| frozen + graph, Phase 1 | - | - | 0.642 [0.594, 0.692] / 0.479 [0.426, 0.547] | 0.536 [0.432, 0.658] / 0.435 [0.318, 0.486] | - | - |
| lora bce_w_alone | 6 | 0.600 / 0.512 | 0.633 [0.568, 0.693] / 0.484 [0.420, 0.556] | 0.536 [0.401, 0.676] / 0.358 [0.223, 0.434] | 12 | 15 |
| lora focal_alone | 4 | 0.598 / 0.501 | 0.653 [0.581, 0.716] / 0.465 [0.382, 0.558] | 0.513 [0.397, 0.634] / 0.390 [0.275, 0.480] | 14 | 12 |
| lora asl_alone | 4 | 0.595 / 0.493 | 0.641 [0.559, 0.713] / 0.453 [0.380, 0.554] | 0.519 [0.401, 0.635] / 0.389 [0.267, 0.483] | 15 | 13 |
| lora bce_w_graph | 4 | 0.616 / 0.530 | 0.667 [0.621, 0.710] / 0.496 [0.434, 0.580] | 0.519 [0.401, 0.647] / 0.344 [0.221, 0.438] | 13 | 14 |
| lora focal_graph | 4 | 0.603 / 0.504 | 0.655 [0.589, 0.715] / 0.473 [0.404, 0.562] | 0.504 [0.416, 0.591] / 0.390 [0.287, 0.450] | 13 | 11 |
| lora asl_graph | 6 | 0.609 / 0.513 | 0.658 [0.597, 0.715] / 0.475 [0.411, 0.561] | 0.518 [0.403, 0.629] / 0.403 [0.282, 0.485] | 13 | 11 |

Paired difference to arm3b (the Phase 1 best) and arm0 (the frozen baseline), micro [CI] / macro [CI]:

| arm | vs | structured | flat |
|---|---|---|---|
| lora bce_w_alone | arm3b | -0.009 [-0.055, +0.018] / +0.005 [-0.034, +0.033] | -0.000 [-0.046, +0.057] / -0.077 [-0.109, -0.033] |
| lora bce_w_alone | arm0 | +0.009 [-0.016, +0.026] / +0.028 [-0.014, +0.074] | +0.027 [-0.017, +0.073] / -0.049 [-0.095, -0.002] |
| lora focal_alone | arm3b | +0.011 [-0.038, +0.048] / -0.014 [-0.060, +0.032] | -0.023 [-0.082, +0.039] / -0.045 [-0.058, -0.005] |
| lora focal_alone | arm0 | +0.029 [-0.001, +0.056] / +0.009 [-0.007, +0.036] | +0.004 [-0.029, +0.035] / -0.018 [-0.038, +0.032] |
| lora asl_alone | arm3b | -0.001 [-0.055, +0.046] / -0.026 [-0.088, +0.020] | -0.017 [-0.072, +0.045] / -0.047 [-0.061, -0.002] |
| lora asl_alone | arm0 | +0.017 [-0.027, +0.058] / -0.003 [-0.031, +0.023] | +0.010 [-0.014, +0.032] / -0.019 [-0.040, +0.033] |
| lora bce_w_graph | arm3b | +0.025 [-0.014, +0.056] / +0.017 [-0.023, +0.044] | -0.017 [-0.063, +0.031] / -0.091 [-0.114, -0.021] |
| lora bce_w_graph | arm0 | +0.043 [+0.010, +0.068] / +0.041 [+0.008, +0.061] | +0.010 [-0.021, +0.050] / -0.063 [-0.100, +0.011] |
| lora focal_graph | arm3b | +0.013 [-0.035, +0.044] / -0.006 [-0.040, +0.029] | -0.033 [-0.096, +0.010] / -0.045 [-0.074, -0.001] |
| lora focal_graph | arm0 | +0.032 [+0.007, +0.053] / +0.018 [-0.005, +0.040] | -0.006 [-0.031, +0.014] / -0.018 [-0.041, +0.033] |
| lora asl_graph | arm3b | +0.016 [-0.029, +0.051] / -0.004 [-0.033, +0.041] | -0.018 [-0.075, +0.017] / -0.032 [-0.052, +0.016] |
| lora asl_graph | arm0 | +0.035 [+0.003, +0.059] / +0.020 [+0.000, +0.057] | +0.009 [-0.051, +0.066] / -0.004 [-0.035, +0.050] |

## Exit criterion

The plan asked for at least +0.03 micro F1 over arm3b on both held-out splits and fewer than 8 zero-F1 concepts. **Not met.**
- Best by nested-CV gold micro: lora bce_w_graph (structured 0.667 vs 0.642, flat 0.519 vs 0.536).
- The best structured micro is 0.667 (lora bce_w_graph), +0.025 over arm3b; the best flat micro is 0.536 (lora bce_w_alone), +0.000 vs arm3b. No arm gains on both splits.
- Zero-F1 concepts stay at 12 to 15 on structured and 11 to 15 on flat.
- Paired intervals against arm3b span zero on every micro and on every structured macro. Against the frozen baseline arm0, the graph LoRA arms gain on
  structured micro (bce_w_graph +0.043 [+0.010, +0.068], asl_graph +0.035 [+0.003, +0.059], focal_graph +0.032 [+0.007, +0.053]; bce_w_graph also +0.041
  macro [+0.008, +0.061]), i.e. fine-tuning plus graph features beats the frozen no-graph baseline, but not the frozen graph arm3b.
- On flat the fine-tuned arms lose macro against arm3b, with intervals that exclude zero for bce_w_graph (-0.091 [-0.114, -0.021]), bce_w_alone (-0.077),
  asl_alone (-0.047) and focal_alone (-0.045) and focal_graph (-0.045 [-0.074, -0.001]); asl_graph is the closest (flat macro 0.403 vs 0.435).
  Fine-tuning does not help the rare concepts, which is where macro is decided. A likely cause is that those concepts have only a handful of gold rows;
  this run did not test it.
- With 116 and 109 held-out rows the intervals are about +/-0.05 on micro and +/-0.07 on macro, so single deltas of 0.02 to 0.03 cannot be told from noise.
- Loss comparison: bce_w gives the best structured micro and the best nested-CV score; focal and asl give higher flat macro than bce_w with the graph
  (focal 0.390, asl 0.403 vs bce_w 0.344). No loss is consistently better across both splits.

## Cost

| arm | train seconds per fit (mean) | train seconds, 5 folds + full fit | peak training vram (mib) |
|---|---|---|---|
| lora bce_w_alone | 193.4 | 1160.5 | 2739 |
| lora focal_alone | 200.3 | 1202.0 | 2740 |
| lora asl_alone | 545.8 | 3275.0 | 2740 |
| lora bce_w_graph | 208.9 | 1253.6 | 2742 |
| lora focal_graph | 207.3 | 1243.7 | 2742 |
| lora asl_graph | 207.0 | 1242.1 | 2742 |

lora asl_alone training was slowed by the two-job GPU contention described under what was not done (545.8 s per fit); the other five ran solo at 193 to 209 s.

Inference (merged adapter, 225 held-out texts, max length 512; all six LoRA combos share one architecture, so the asl_alone adapter was measured):

| encoder | adapter file (mb) | merged fp16 (mb) | gpu fp16 ms per text, batch 32 | gpu fp16 ms per text, batch 1 | gpu peak vram (mib) | cpu 1 thread fp32 ms per text |
|---|---|---|---|---|---|---|
| frozen CodeRankEmbed | - | 273.5 | 5.26 | 16.07 | 735 | 277.8 |
| LoRA-merged CodeRankEmbed | 12.41 | 273.5 | 5.33 | 16.57 | 735 | 276.2 |

Once merged the fine-tuned model costs the same as the frozen one to run; the price is training (about 3.5 minutes per fit on an 8 GB card with gradient
checkpointing; without it peak memory was 8.4 GiB and an epoch took about 95 s) and shipping a 12 MB adapter plus the head. The graph variant still needs
both the fine-tuned encoder (the file itself) and the frozen encoder (its neighbours), so a graph-aware deployment loads two encoders.
The 1-thread CPU figure (about 0.28 s per text) is the practical limit for a CPU-only deployment.

## What was not done

- bge-small LoRA: deferred. A first attempt run alongside the CodeRank job thrashed the 8 GB card and was stopped; the trainer supports it (--tag bge-small)
  and the split pack is exported, but no bge-small fine-tune results exist.
- Distillation of the fine-tuned model into a small head and the 400-row hand-labelling pass were not part of this run.
- Each LoRA variant ran once at one seed; no hyperparameter search (rank, learning rate, epochs beyond 6) was done.

## Reproduce


    python export_ft_pack.py --pack PACK --cache CACHE --out FT --tag coderank
    python ft_train.py --pack-dir FT --losses bce_w,focal,asl --variants alone,graph --grad-ckpt --save-adapter --out FT/out_coderank   # on the GPU
    python eval_ft.py --pack PACK --cache CACHE --out OUT_P1 --ft-dir FT/out_coderank --save results/phase15
    python ft_latency.py --pack-dir FT --adapter FT/out_coderank/<combo>/adapter --out latency_lora.json   # on the GPU
