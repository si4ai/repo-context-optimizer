# Phase 2 results: permissive public-repo mining and the effect of mined silver rows

Phase 2 of the concept classifier benchmark (branch exp/classifier-benchmark). The mining code is mine_select.py, mine_extract.py,
mine_collect_texts.py, bench/mine_text.py and phase2.py in this folder; the compact outputs are in results/phase2/. No third-party
repo contents, embeddings, pickles or corpora are committed: only code, the repo manifest (names, urls, pinned shas, license ids),
counts and metrics. Clones were made on the local GPU workstation, one repo at a time, and deleted as soon as the repo was processed.

## Pipeline

1. **select** (mine_select.py): GitHub search by topic and language for 18 target concepts, stars 150 to 30,000, not a fork, not archived,
   under 30 MB, pushed since 2024-06. A repo is kept only when the repository endpoint reports SPDX id MIT, Apache-2.0, BSD-2-Clause or
   BSD-3-Clause. Every corpus repo (train and both held-out splits), its owner, the blocked orgs and the blocked repo ids are excluded;
   one repo per owner; at most 60 repos per language. Candidates: 1,463; selected and verified: 240; the head sha is pinned with git ls-remote.
2. **extract** (mine_extract.py): shallow fetch of the pinned sha, rco extractors for definitions, rco file_graph for import neighbours,
   per-language import patterns, names scores from the taxonomy name hints (names config, label space only). Up to 25 files whose path
   matches a target concept, 12 other files (at most 20 percent tests) and 6 modules per repo, 11 languages (python, js/ts, go, java, kotlin,
   csharp, rust, c/c++, php, ruby, swift). 6,096 rows from 240 repos, none failed.
3. **embed**: CodeRankEmbed and bge-small on the local GPU workstation GPU (13,924 distinct row and neighbour texts, 61 s and 14 s).
4. **dedup** (phase2.py label): exact blob sha, exact normalised text (also against all train and held-out texts), empty rows, and 3-gram
   minhash (64 permutations, estimated jaccard >= 0.85 vs the corpus, >= 0.9 within the mined rows).
5. **weak labels by agreement**: a teacher (frozen CodeRankEmbed self + names + neighbour means, no struct block, LR + S6, trained on the
   original train rows only; held-out 0.638 / 0.463 structured, 0.492 / 0.398 flat) and the lexical names rule must both fire on a concept
   (names >= 0.3 and teacher >= 0.650). The kept label set is the agreed set. Selection: concepts that had F1 = 0 on a held-out split for arm3b or arm0 (23 concepts),
   at most 120 rows per concept, 30 per repo, 50 percent per language per concept, round-robin over repos. The Phase 1 next-steps plan also named a
   cleanlab pass over the mined rows; it was not run (the agreement filter takes its place, because teacher-vs-label disagreement is what
   cleanlab would flag). Hand labelling of about 400 gold rows was not done (needs a human labeller).

## Mined corpus stats

| item | value |
|---|---|
| repos selected (license verified) | 240 |
| repos contributing kept rows | 219 |
| licenses, selected | Apache-2.0 40, BSD-2-Clause 4, BSD-3-Clause 16, MIT 180 |
| licenses, contributing | Apache-2.0 39, BSD-2-Clause 4, BSD-3-Clause 15, MIT 161 |
| contributing repos by language | go 42, typescript 32, javascript 25, c# 23, python 20, rust 17, java 16, php 15, c++ 8, kotlin 6, c 6, swift 5, ruby 4 |
| kept rows by language | js 472, go 355, csharp 189, php 155, rust 149, python 138, java 132, c 120, kotlin 57, swift 48, ruby 28 |
| rows extracted / after dedup / kept | 6096 / 6053 / 1843 |
| dropped: blob dup / empty / near-dup vs corpus / near-dup within mined | 12 / 23 / 0 / 8 |
| overlap with locked held-out repos | 0 (asserted by repo id, and owners excluded at selection) |

Added rows for the zero-F1 target concepts (a kept row can carry several concepts):

| concept | gold train | silver train | held-out support | names hits | teacher hits | agreed | kept |
|---|---|---|---|---|---|---|---|
| arch.mvc | 6 | 12 | 2 | 506 | 186 | 162 | 125 |
| layer.api | 23 | 61 | 15 | 696 | 681 | 495 | 208 |
| layer.ui | 22 | 149 | 5 | 197 | 166 | 126 | 120 |
| net.client | 16 | 51 | 14 | 243 | 221 | 162 | 127 |
| net.http | 59 | 167 | 36 | 499 | 533 | 342 | 195 |
| net.server | 12 | 41 | 3 | 422 | 208 | 186 | 139 |
| net.transport | 11 | 49 | 1 | 296 | 190 | 144 | 125 |
| ood.inheritance | 12 | 0 | 8 | 180 | 26 | 24 | 24 |
| ood.interface | 18 | 81 | 8 | 491 | 343 | 317 | 169 |
| ood.value_object | 18 | 20 | 9 | 193 | 174 | 86 | 86 |
| parse.codegen | 12 | 33 | 4 | 230 | 163 | 124 | 120 |
| parse.lexer | 2 | 35 | 2 | 119 | 92 | 91 | 91 |
| pattern.chain | 7 | 94 | 9 | 316 | 145 | 114 | 114 |
| pattern.decorator | 4 | 19 | 1 | 98 | 77 | 61 | 61 |
| pattern.factory | 5 | 8 | 5 | 311 | 71 | 70 | 70 |
| pattern.strategy | 8 | 9 | 11 | 157 | 145 | 43 | 43 |
| pattern.visitor | 4 | 30 | 2 | 21 | 9 | 7 | 7 |
| scm.vcs | 3 | 48 | 2 | 227 | 228 | 208 | 127 |
| xcut.auth | 5 | 131 | 4 | 0 | 93 | 0 | 0 |
| xcut.caching | 7 | 50 | 7 | 192 | 198 | 168 | 127 |
| xcut.concurrency | 21 | 306 | 7 | 212 | 356 | 153 | 131 |
| xcut.i18n | 10 | 6 | 1 | 64 | 24 | 23 | 23 |
| xcut.logging | 11 | 55 | 4 | 192 | 184 | 174 | 126 |

xcut.auth got 0 rows: the taxonomy has no name hints that fire on it, so the names rule never agrees. pattern.visitor (7), ood.inheritance (24)
and xcut.i18n (23) are limited by how few files both signals accept.

## Effect on the locked held-out splits

Arms use [self embedding, names, imported / importer neighbour means, log counts] with no struct block (the struct features of the
original corpus cannot be recomputed for new rows). Same repo-grouped folds, threshold and names gate tuned on gold out-of-fold rows,
same held-out rows, C = 10. The baseline arm is trained on the original 2,807 rows; the other adds the 1,843 mined rows at the weight shown.
Each cell is micro [95 percent CI] / macro [95 percent CI] from 1,000 repo-grouped bootstrap resamples; the last two columns count supported concepts with F1 = 0.

| arm | structured micro / macro | flat micro / macro | zero-f1 structured | zero-f1 flat |
|---|---|---|---|---|
| coderank, original rows | 0.638 [0.562, 0.721] / 0.463 [0.381, 0.545] | 0.492 [0.383, 0.595] / 0.398 [0.269, 0.439] | 14 | 12 |
| coderank, + mined, w = 0.15 | 0.637 [0.574, 0.702] / 0.477 [0.403, 0.558] | 0.487 [0.380, 0.588] / 0.362 [0.237, 0.430] | 13 | 13 |
| coderank, + mined, w = 0.5 (exploratory) | 0.644 [0.597, 0.694] / 0.464 [0.412, 0.544] | 0.515 [0.400, 0.625] / 0.391 [0.276, 0.468] | 14 | 12 |
| bge-small, original rows | 0.642 [0.574, 0.707] / 0.451 [0.362, 0.528] | 0.484 [0.399, 0.577] / 0.403 [0.293, 0.429] | 14 | 11 |
| bge-small, + mined, w = 0.15 | 0.648 [0.578, 0.714] / 0.443 [0.361, 0.524] | 0.500 [0.390, 0.616] / 0.391 [0.266, 0.452] | 15 | 12 |

Paired difference to the same encoder without mined rows (micro [CI] / macro [CI]):

| arm | structured | flat |
|---|---|---|
| coderank, w = 0.15 | -0.002 [-0.022, +0.021] / +0.014 [-0.008, +0.047] | -0.005 [-0.019, +0.010] / -0.036 [-0.059, +0.017] |
| coderank, w = 0.5 (exploratory) | +0.006 [-0.025, +0.048] / +0.000 [-0.021, +0.046] | +0.023 [+0.013, +0.036] / -0.006 [-0.016, +0.034] |
| bge-small, w = 0.15 | +0.005 [+0.002, +0.009] / -0.008 [-0.028, +0.010] | +0.016 [-0.010, +0.054] / -0.013 [-0.039, +0.025] |

Reading:
- Mined silver rows at the standard silver weight (0.15) are neutral: every paired interval spans zero except the bge-small structured micro
  (+0.005, interval 0.002 to 0.009, a gain too small to matter). The coderank flat macro falls 0.036 (interval -0.059 to +0.017).
- w = 0.5 was run after seeing the w = 0.15 held-out result, so treat it as exploratory: flat micro +0.023 (interval +0.013 to +0.036,
  narrow because the paired resample keeps most decisions identical) with macro flat. It is still below arm3b flat micro (0.536), which also has the struct block.
- Zero-F1 concepts (supported concepts with F1 = 0), coderank w = 0.15: net.server rescued on structured, xcut.concurrency on flat; parse.parser
  and pattern.chain fall to 0 on flat. At w = 0.5: net.server again, layer.util on flat; pattern.observer (structured) and pattern.chain (flat) lost.
  bge-small w = 0.15 rescues none and loses xcut.caching (structured) and pattern.chain (flat). Net counts stay 12 to 15: agreement-filtered rows
  are cleaner than raw names hits but add little the corpus lacks (a lexical hit plus a teacher trained on a mostly Python corpus).
- The mined rows share the teacher's blind spots by construction (they only exist where the teacher agreed with names). Gold labels
  on non-Python repos, not more silver, are the likely next lever (the plan's hand-labelling step).

## What transfers to the-mill #975 / #976

- Do not mine public text to enlarge an office-functions silver set: when the teacher is trained on the same few examples and a lexical
  rule, the rows it accepts add no new signal.
- The mining discipline carries over: verified-license metadata, owner and repo exclusion against the held-out set before extraction, exact
  and minhash dedup against held-out text, and an assertion that no mined group id appears in the held-out groups.
- If more data is wanted, spend it on gold labels for the zero-F1 classes and on a larger flat held-out split, and keep the bootstrap
  intervals in every comparison (held-out gaps of 0.02 are noise at these sizes).

## Reproduce


    GH_TOKEN=... python mine_select.py --pack PACK --out manifest_mined.json --target 240
    python mine_extract.py --manifest manifest_mined.json --kit KIT --labels PACK/eval_concepts.json --out ROWS --scratch SCRATCH --workers 3
    python mine_collect_texts.py --rows ROWS --out texts_mined.jsonl      # then gpu_embed.py for coderank and bge-small, merge into CACHE/emb
    python phase2.py label --pack PACK --cache CACHE --out OUT_P1 --rows ROWS --work WORK --compact-to results/phase2
    python phase2.py eval  --pack PACK --cache CACHE --out OUT_P1 --work WORK --compact-to results/phase2 [--w-mined 0.5 --models coderank]

KIT is a folder holding the rco src/ tree, tools/concept_baseline.py, bench/mine_text.py and the taxonomy json. The manifest of repos that
contributed rows is results/phase2/manifest_mined_used.json.
