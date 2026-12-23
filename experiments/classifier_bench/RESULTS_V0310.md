# RCO 0.3.10 facts: frozen CodeRankEmbed + graph benchmark

One comparison: does adding the language-agnostic facts of RCO 0.3.10 (sig and doc parity, card
1622; normalized external imports and attrs.decorators, card 1623) to the structured row text move
the frozen CodeRankEmbed arms? The classifier, folds, thresholds, gate, pack, labels, structural
features and graph neighbour lists are unchanged; only the text that CodeRankEmbed embeds changes
(self text and the neighbour pool text). run_phase1.py is used unmodified (`--arms arm0,arm3`).

## What changed in the text

Each text keeps the six original lines and adds three: `signatures:` (top-level name plus sig, up
to 8), `decorators:` (attrs.decorators, up to 10), `externals:` (`rco map --imports`, up to 12). An
empty `docs:` line is filled from the extractor file doc. Built by build_texts_v0310.py from the
pinned clones; the distinct text count is 6,615, the same as the original run.

Feature coverage (share of texts with a non-empty field; mean items per text in brackets):

| Group | n | signatures | decorators | externals | old imports | old docs | doc filled | mean chars old -> new |
|---|---|---|---|---|---|---|---|---|
| rows, Python files | 2,257 | 0.957 (4.1) | 0.491 (1.8) | 0.881 (4.3) | 0.907 | 0.688 | 0.000 | 411 -> 666 |
| rows, non-Python files | 192 | 0.859 (3.0) | 0.000 (0.0) | 0.411 (1.7) | 0.490 | 1.000 | 0.000 | 207 -> 379 |
| rows, modules | 583 | 0.991 (6.9) | 0.768 (4.6) | 0.942 (8.1) | 0.640 | 0.240 | 0.588 | 725 -> 1,205 |
| graph pool, Python | 4,822 | 0.951 (4.1) | 0.529 (2.3) | 0.846 (4.0) | 0.798 | 0.640 | 0.000 | 404 -> 674 |
| graph pool, non-Python | 472 | 0.644 (2.0) | 0.042 (0.1) | 0.280 (0.5) | 0.292 | 0.998 | 0.000 | 164 -> 294 |

Non-Python decorators are near zero because the corpus has only Python, Go and JS/TS files (the
new JS/TS decorator coverage rarely fires on this sample). Four texts collide on the original text
(path tokens equal); the first wins.

## Held-out results (each split scored once)

Baseline is the committed Phase 1 run (arm3b reproduced exactly; arm0_frozen_repro also reproduced
exactly in this run: 0.624 / 0.455 structured, 0.509 / 0.408 flat).

| Arm | split | micro F1 base -> v0.3.10 | macro F1 base -> v0.3.10 | zero-F1 classes base -> v0.3.10 |
|---|---|---|---|---|
| arm3b_coderank_graph | structured (116 rows, 46 classes) | 0.642 -> 0.644 | 0.479 -> 0.456 | 13 -> 14 |
| arm3b_coderank_graph | flat (109 rows, 36 classes) | 0.536 -> 0.523 | 0.435 -> 0.424 | 9 -> 10 |
| arm3a_coderank_lr | structured | 0.633 -> 0.641 | 0.498 -> 0.492 | 11 -> 12 |
| arm3a_coderank_lr | flat | 0.489 -> 0.502 | 0.339 -> 0.374 | 14 -> 13 |
| arm3c_bge_plus_coderank | structured | 0.654 -> 0.663 | 0.523 -> 0.514 | 10 -> 11 |
| arm3c_bge_plus_coderank | flat | 0.507 -> 0.529 | 0.362 -> 0.424 | 14 -> 12 |
| arm3d_bge_coderank_graph | structured | 0.627 -> 0.639 | 0.475 -> 0.455 | 13 -> 14 |
| arm3d_bge_coderank_graph | flat | 0.531 -> 0.519 | 0.418 -> 0.411 | 10 -> 10 |

Gold CV (nested, train repos): arm3b micro 0.585 -> 0.587, macro 0.476 -> 0.477.

## Reading

- The facts do not move the graph arm: micro within +-0.013, macro down 0.011 to 0.023, one more
  zero-F1 class on each split. With 116 and 109 held-out rows the differences are inside noise.
- Self-embedding arms (arm3a, arm3c) lean slightly up, mostly on the flat split (arm3c flat macro
  +0.062), but also within noise; no paired bootstrap was run.
- arm3c and arm3d use bge-small on the original texts (its cache is not rebuilt), so only the
  CodeRankEmbed side reads the new facts there.
- Embedding cost: the longer texts raised GPU ms per text from 2.0 to 3.6 (fp16, local GPU
  workstation, max length 512).

## Reproduce

```
python build_texts_v0310.py --pack DATA/rco_v2 --clones CLONES --graph CACHE/graph_rco_v2.pkl --out OUT
# GPU host: python gpu_embed.py --texts OUT/texts_v0310.jsonl --model nomic-ai/CodeRankEmbed --tag coderank --out GPU_OUT
python import_v0310_emb.py --cache CACHE --raw GPU_OUT/coderank.npz --facts OUT/facts_v0310.json --meta GPU_OUT/coderank.meta.json --out CACHE_V0310
python run_phase1.py --pack DATA/rco_v2 --cache CACHE_V0310 --out OUT/run --arms arm0,arm3
```

Raw outputs: results/v0310/ (results.json, results.md, coverage_v0310.json, compare_v0310.json).
