# Stacked 4-step concept classifier sweep

A greedy stack on top of the frozen encoder + graph recipe (arm3b of Phase 1, RESULTS_PHASE1.md).
Each step adds one idea to the stack kept so far, and a step is kept only if its train-only
validation score beats the kept stack by more than 0.002. Selection uses only the train-only,
repo-grouped nested CV on gold rows ("validation"); the held-out splits are scored once for the
chosen candidate of each step and never pick anything.

- val_score = (validation micro F1 + validation macro F1) / 2.
- hs = heldout_structured (116 rows, 46 supported concepts); hf = heldout_flat (109 rows, 36 supported).
- zero = supported concepts with F1 = 0 on that split.
- Baseline (step 1 reference): CodeRankEmbed on the original texts + graph, the arm3b recipe.
  Validation 0.585 / 0.476 (zero 6), val_score 0.5305; hs 0.642 / 0.479 (zero 13); hf 0.536 / 0.435 (zero 9).
- Head in every step unless noted: one-vs-rest logistic regression, global threshold plus the names
  gate (global_s6), min support 3. C is the best of the step's grid on validation.
- Caveat, as in earlier phases: held-out sets are small; one flipped concept on one row moves micro
  F1 by about 0.01. Treat held-out gaps under about 0.02 as noise. No paired bootstrap was run.

Raw state: stack/out/state.json (experiment folder, not committed); driver: stack_eval.py.

## Summary of the stack

| Step | What it tests | Winner | Decision | val micro / macro / zero | val_score | hs micro / macro / zero | hf micro / macro / zero | head MB | train s |
|---|---|---|---|---|---|---|---|---|---|
| 1 | frozen encoder (CodeRankEmbed, jina-embeddings-v2-base-code, Qwen3-Embedding-0.6B, Qodo-Embed-1-1.5B) + graph | Qodo-Embed-1-1.5B | kept | 0.586 / 0.498 / 4 | 0.542 | 0.643 / 0.463 / 13 | 0.517 / 0.425 / 9 | 2.13 | 50.0 |
| 2 | + concept prototype similarities (plain vs sig text), 118 dims | sig | kept | 0.604 / 0.517 / 4 | 0.5605 | 0.665 / 0.515 / 10 | 0.550 / 0.409 / 10 | 2.18 | 106.5 |
| 3 | + TF-IDF of path, externals and decorators facts (1,596 dims), weight 0.5 vs 1.0 | weight 0.5 | kept | 0.617 / 0.523 / 5 | 0.57 | 0.654 / 0.499 / 10 | 0.522 / 0.338 / 14 | 2.89 | 65.9 |
| 4 | head and threshold tuning: class_weight x C, per-class thresholds, MLP head | balanced, C=1.0, global_s6 (step 3 config) | reverted | 0.617 / 0.523 / 5 | 0.57 | 0.654 / 0.499 / 10 | 0.522 / 0.338 / 14 | 2.89 | 65.7 |

Final kept model: step 3 stack (Qodo-Embed-1-1.5B + graph + sig prototype similarities + facts TF-IDF
at weight 0.5, LR balanced C=1.0, global_s6), 6,440 dims, val_score 0.57 (+0.0395 over the baseline).

## Step 1: frozen encoder choice

Same features as arm3b (self embedding, imported and importer neighbour means, structural and names
features), with the encoder swapped. The encoders were embedded on the local GPU workstation
(fp16, max length 512, 6,615 distinct texts). coderank_orig embeds the original texts; the other
tags embed the RCO 0.3.10 facts texts (RESULTS_V0310.md).

| encoder | dims | C | val micro / macro / zero | val_score | hs micro / macro / zero | hf micro / macro / zero | head MB | train s | GPU ms/text | params M | fp32 MB |
|---|---|---|---|---|---|---|---|---|---|---|---|
| coderank_orig (baseline) | 2,422 | 10.0 | 0.585 / 0.476 / 6 | 0.5305 | 0.642 / 0.479 / 13 | 0.536 / 0.435 / 9 | 1.09 | 19.0 | 2.12 | 136.7 | 547.9 |
| CodeRankEmbed (0.3.10 facts) | 2,422 | 10.0 | 0.585 / 0.476 / 6 | 0.5305 | 0.642 / 0.479 / 13 | 0.536 / 0.435 / 9 | 1.09 | 22.9 | 2.12 | 136.7 | 547.9 |
| jina-embeddings-v2-base-code | 2,422 | 1.0 | 0.581 / 0.494 / 5 | 0.5375 | 0.637 / 0.462 / 13 | 0.550 / 0.432 / 10 | 1.09 | 12.4 | 1.763 | 160.9 | 644.7 |
| Qwen3-Embedding-0.6B | 3,190 | 10.0 | 0.588 / 0.492 / 5 | 0.54 | 0.654 / 0.475 / 12 | 0.532 / 0.429 / 10 | 1.44 | 37.0 | 32.799 | 595.8 | 2384.6 |
| Qodo-Embed-1-1.5B (winner) | 4,726 | 1.0 | 0.586 / 0.498 / 4 | 0.542 | 0.643 / 0.463 / 13 | 0.517 / 0.425 / 9 | 2.13 | 50.0 | 12.879 | 1543.3 | 6175.3 |

Takeaway: Qodo-Embed-1-1.5B wins on validation by 0.0115 over the baseline, but the four encoders
are within 0.0115 of each other, and on held-out Qodo is not better than the baseline (hs macro
0.463 vs 0.479, hf micro 0.517 vs 0.536). Qwen3-Embedding-0.6B has the best hs micro (0.654). The
gain comes with a much larger encoder: 6,175 MB fp32 and 12.9 GPU ms/text against 548 MB and
2.1 ms for CodeRankEmbed. The 0.3.10 facts text does not change CodeRankEmbed here (identical rows).

## Step 2: concept prototype similarities

For each of the 59 concepts, a prototype text is embedded with the step 1 winner, and the file's
cosine similarity to each prototype is added as features: a per-concept z-score over the train
rows (clipped to +-5) and a per-row standardized copy, scaled by 0.3 (2 x 59 = 118 dims).
"plain" prototypes are the concept name, definition and aliases; "sig" adds the taxonomy's
example_signal line.

| variant | dims | C | val micro / macro / zero | val_score |
|---|---|---|---|---|
| plain | 4,844 | 10.0 | 0.608 / 0.512 / 5 | 0.56 |
| sig (best) | 4,844 | 10.0 | 0.604 / 0.517 / 4 | 0.5605 |

Held-out for sig: hs 0.665 / 0.515 / 10, hf 0.550 / 0.409 / 10; head 2.18 MB; train 106.5 s.
Decision: kept (0.5605 > 0.542 + 0.002).

Takeaway: prototype similarities are the clearest gain of the sweep. Validation rises by 0.0185
over step 1, hs rises to 0.665 / 0.515 with zero-F1 concepts 13 -> 10, and hf micro rises to
0.550. hf macro slips from 0.425 to 0.409. sig and plain are tied on validation (0.0005 apart).

## Step 3: facts TF-IDF

Typed tokens from the RCO 0.3.10 facts text (path tokens prefixed p:, externals x: and their top
segment x_top:, decorators d: and d_top:), TF-IDF with sublinear tf, min_df 3, L2 norm, fitted on
the train rows only: 1,596 dims. The block is scaled by weight 0.5 or 1.0 and appended.

| weight | dims | C | val micro / macro / zero | val_score |
|---|---|---|---|---|
| 0.5 (best) | 6,440 | 1.0 | 0.617 / 0.523 / 5 | 0.57 |
| 1.0 | 6,440 | 1.0 | 0.610 / 0.524 / 4 | 0.567 |

Held-out for weight 0.5: hs 0.654 / 0.499 / 10, hf 0.522 / 0.338 / 14; head 2.89 MB; train 65.9 s.
Decision: kept (0.57 > 0.5605 + 0.002).

Takeaway: the facts block lifts validation by 0.0095, but held-out moves the other way against
step 2: hs 0.665 / 0.515 -> 0.654 / 0.499, hf 0.550 / 0.409 -> 0.522 / 0.338, and hf zero-F1
concepts 10 -> 14. The validation gain does not transfer, and the flat split loses most. Under the
pre-registered rule the step stays kept, but it is the weakest link of the final stack.

## Step 4: head and threshold tuning

On the step 3 features: (a) class_weight balanced or none x C in {1, 3, 10, 30}; (b) per-class
thresholds (perclass_s6) on the best (a) config with min support 3, 5, 8; (c) a one-hidden-layer
MLP head (256 units). LightGBM was in the code path but did not run: it is skipped above 6,000
dims and the stack has 6,440.

| candidate | C | class_weight | mode | min_sup | val micro / macro / zero | val_score |
|---|---|---|---|---|---|---|
| s4a_cwbalanced_C1.0 (winner) | 1.0 | balanced | global_s6 | 3 | 0.617 / 0.523 / 5 | 0.57 |
| s4a_cwbalanced_C3.0 | 3.0 | balanced | global_s6 | 3 | 0.607 / 0.527 / 4 | 0.567 |
| s4a_cwbalanced_C10.0 | 10.0 | balanced | global_s6 | 3 | 0.604 / 0.520 / 4 | 0.562 |
| s4a_cwbalanced_C30.0 | 30.0 | balanced | global_s6 | 3 | 0.596 / 0.510 / 4 | 0.553 |
| s4a_cwNone_C1.0 | 1.0 | none | global_s6 | 3 | 0.595 / 0.500 / 5 | 0.5475 |
| s4a_cwNone_C3.0 | 3.0 | none | global_s6 | 3 | 0.605 / 0.503 / 5 | 0.554 |
| s4a_cwNone_C10.0 | 10.0 | none | global_s6 | 3 | 0.600 / 0.496 / 5 | 0.548 |
| s4a_cwNone_C30.0 | 30.0 | none | global_s6 | 3 | 0.591 / 0.491 / 5 | 0.541 |
| s4b_perclass_ms3 | 1.0 | balanced | perclass_s6 | 3 | 0.580 / 0.500 / 4 | 0.54 |
| s4b_perclass_ms5 | 1.0 | balanced | perclass_s6 | 5 | 0.592 / 0.506 / 5 | 0.549 |
| s4b_perclass_ms8 | 1.0 | balanced | perclass_s6 | 8 | 0.589 / 0.503 / 5 | 0.546 |
| s4c_mlp | 1.0 | balanced | global_s6 | 3 | 0.614 / 0.496 / 6 | 0.555 |

Held-out for the winner (s4_final_lr): hs 0.654 / 0.499 / 10, hf 0.522 / 0.338 / 14; head 2.89 MB;
train 65.7 s. Decision: reverted (0.57 is not above 0.57 + 0.002); the step 3 config is final.

Takeaway: nothing beats the step 3 configuration. Balanced class weights beat none, stronger
regularization (C=1.0) is best, per-class thresholds overfit again (best 0.549, as in Phase 1),
and the MLP head (0.555) does not beat LR.

## Findings

1. Validation improved steadily (0.5305 -> 0.542 -> 0.5605 -> 0.57), but held-out did not follow
   on the flat split. Against the baseline, the final stack moves hs 0.642 / 0.479 -> 0.654 / 0.499
   (zero 13 -> 10) and hf 0.536 / 0.435 -> 0.522 / 0.338 (zero 9 -> 14).
2. The step 2 stack (Qodo + graph + sig prototypes) is the best held-out model of the sweep:
   hs 0.665 / 0.515 (zero 10), hf 0.550 / 0.409 (zero 10). It beats the baseline on hs and on hf
   micro, and is within 0.026 of it on hf macro.
3. Step 3 is kept by the validation rule but hurts both held-out splits, mostly hf macro
   (-0.071 vs step 2). A larger flat held-out split or a paired bootstrap is needed before
   trusting either verdict.
4. Encoder choice matters less than features: encoders span 0.0115 on validation, prototypes add
   0.0185. Qodo costs about 11x the fp32 size and 6x the GPU time of CodeRankEmbed.
5. Head tuning is exhausted for this feature set: LR with balanced weights, C=1.0 and one global
   threshold plus the names gate remains the best head.

## Precision vs recall, thresholds and next steps

- Current decision rule: one global threshold chosen on train-only gold OOF predictions for the
  highest micro F1 (ties to macro F1, then the lower threshold), plus the soft names gate. F1
  weighs a false positive and a false negative equally, so this rule is F1-balanced, not
  recall-biased. The sweep reports only F1 and zero-F1 counts; precision and recall were not
  recorded separately.
- Preference for RCO: the concept tags feed discovery and context for agents, so a missed concept
  (false negative) hides a relevant file, while an extra concept (false positive) only adds a
  candidate the agent can discard. The preference is recall-biased: accept more false positives
  to reduce false negatives, within a precision floor so the context does not fill with noise.
  (Trigger or action tools would make the opposite choice.)
- Next steps:
  1. Report precision and recall per split for the baseline, the step 2 stack and the final stack,
     so the flat regression can be read as lost recall, added false positives, or both.
  2. Re-tune the global threshold on train-only gold OOF with a recall-leaning objective (F-beta
     with beta > 1, or maximum recall at a stated precision floor), and document the chosen beta
     or floor and why. Score held-out once afterwards.
  3. Revisit step 3: compare step 2 and step 3 with a repo-grouped paired bootstrap, and consider
     dropping the facts TF-IDF block if the held-out loss holds.
  4. Test the step 2 prototype features on the cheaper CodeRankEmbed encoder, to see whether the
     gain needs the 1.5B encoder.
  5. Zero-F1 classes remain the main gap (10 to 14 on held-out); they need gold labels, not more
     head tuning.

## Reproduce

The driver and embeddings live in the experiment folder outside the repo (not committed):

```
python stack_eval.py --stage 1
python stack_eval.py --stage 1 --tags qodo
python stack_eval.py --stage 2
python stack_eval.py --stage 3
python stack_eval.py --stage 4
```

Stages chain through state.json.
