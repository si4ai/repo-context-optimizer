# Comparison of rco suspects vs pinned open-source scanners (card 1486)

This report compares `rco suspects` against four pinned open-source scanners
on the same inputs: `malcontent`, `guarddog`, `semgrep` (CE
with pinned `semgrep-rules`), and `zizmor`.

The comparison harness lives in `si4ai/rco-suspects-eval` (`compare/` and
`.github/workflows/compare.yml`). Nothing here says code is clean or safe; it
compares what each scanner reports on the same inputs.

## Provenance and pins

- Harness repo: `si4ai/rco-suspects-eval` (compare workflow run `50768555915`,
  completed 2026-12-21, `main` at `7217d66`; no-fetch CI guard for card 1587
  subsequently merged at `a0d472f`).
- Tool versions pinned in `compare/pins.json`:
  - `rco`: commit `7b31343fc3` (`release/0.3.4`, default `--min-confidence medium`)
  - `malcontent`: `v1.28.5` (installed from the pinned official image layer)
  - `guarddog`: `3.2.0`
  - `semgrep`: `1.190.0` (with pinned `semgrep-rules`)
  - `zizmor`: `1.33.1`
- Isolation boundary: `compare.yml` reads no malware samples. Inputs are `rco`'s
  own seeded fixtures from `tools/suspects_corpus.py` plus public clean
  real-code repos. The malware dataset evaluation (`eval.yml`) runs exclusively
  inside a disposable GitHub Actions runner (`unshare --net`, read-only
  `tmpfs` with `noexec,nosuid,nodev`, in-memory `zipfile` decryption, and
  `GIT_NO_LAZY_FETCH=1`), emitting scores and row IDs only.

## How scores are computed

- Location scoring: a scanner gets credit for a seeded case if it emits any
  finding on the seeded file (and line window where reported), regardless of
  each tool's own rule taxonomy.
- Exact scoring for `rco suspects` (`tools/suspects_measure.py`) also checks
  the exact sign and line.
- Note on seeded sets: the same authors wrote `rco`'s rules and the seeded
  cases, so seeded recall for `rco` is an upper bound. The clean real-code
  noise table below measures false-positive volume on 3,816 real files.

## Seeded set: dev (100 seeds)

`rco` exact score (`suspects_measure.py`): precision `0.99`, recall `0.99`
(tp 99, fp 1, miss 1).

| tool | seeded | caught | false positives | precision | recall |
|---|---:|---:|---:|---:|---:|
| rco (location) | 100 | 99 | 1 | 0.99 | 0.99 |
| malcontent (location) | 100 | 53 | 30 | 0.62 | 0.53 |
| guarddog (location) | 100 | 15 | 2 | 0.88 | 0.15 |
| semgrep (location) | 100 | 38 | 6 | 0.86 | 0.38 |
| zizmor (location) | 100 | 0 | 0 | - | 0.00 |

Per-sign recall (caught / seeded):

| sign | rco | malcontent | guarddog | semgrep | zizmor | rco exact fp |
|---|---:|---:|---:|---:|---:|---:|
| 1 hidden-execution | 19/19 | 13/19 | 2/19 | 11/19 | 0/19 | 0 |
| 2 obfuscation | 13/13 | 1/13 | 1/13 | 5/13 | 0/13 | 1 |
| 3 install-hooks | 12/12 | 4/12 | 2/12 | 5/12 | 0/12 | 0 |
| 4 auth-backdoor | 8/8 | 1/8 | 0/8 | 2/8 | 0/8 | 0 |
| 5 trigger-condition | 5/5 | 5/5 | 0/5 | 0/5 | 0/5 | 0 |
| 6 network | 9/9 | 9/9 | 4/9 | 4/9 | 0/9 | 0 |
| 7 exfiltration | 4/4 | 4/4 | 3/4 | 2/4 | 0/4 | 0 |
| 8 process-file-abuse | 18/18 | 13/18 | 2/18 | 6/18 | 0/18 | 0 |
| 9 supply-chain | 6/7 | 0/7 | 0/7 | 1/7 | 0/7 | 0 |
| 10 weakened-check | 5/5 | 3/5 | 1/5 | 2/5 | 0/5 | 0 |

## Seeded set: held-out (89 seeds)

`rco` exact score (`suspects_measure.py`): precision `0.93`, recall `0.94`
(tp 84, fp 6, miss 5).

| tool | seeded | caught | false positives | precision | recall |
|---|---:|---:|---:|---:|---:|
| rco (location) | 89 | 84 | 5 | 0.94 | 0.94 |
| malcontent (location) | 89 | 56 | 40 | 0.55 | 0.63 |
| guarddog (location) | 89 | 14 | 3 | 0.82 | 0.16 |
| semgrep (location) | 89 | 22 | 10 | 0.67 | 0.25 |
| zizmor (location) | 89 | 0 | 0 | - | 0.00 |

Per-sign recall (caught / seeded):

| sign | rco | malcontent | guarddog | semgrep | zizmor | rco exact fp |
|---|---:|---:|---:|---:|---:|---:|
| 1 hidden-execution | 16/16 | 12/16 | 4/16 | 8/16 | 0/16 | 2 |
| 2 obfuscation | 8/8 | 3/8 | 1/8 | 2/8 | 0/8 | 0 |
| 3 install-hooks | 7/7 | 5/7 | 1/7 | 1/7 | 0/7 | 1 |
| 4 auth-backdoor | 4/8 | 2/8 | 0/8 | 0/8 | 0/8 | 0 |
| 5 trigger-condition | 4/5 | 3/5 | 0/5 | 0/5 | 0/5 | 0 |
| 6 network | 8/8 | 8/8 | 3/8 | 2/8 | 0/8 | 0 |
| 7 exfiltration | 5/5 | 5/5 | 4/5 | 2/5 | 0/5 | 0 |
| 8 process-file-abuse | 15/15 | 13/15 | 1/15 | 6/15 | 0/15 | 2 |
| 9 supply-chain | 8/8 | 0/8 | 0/8 | 1/8 | 0/8 | 1 |
| 10 weakened-check | 9/9 | 5/9 | 0/9 | 2/9 | 0/9 | 0 |

## Seeded set: diff (14 seeds)

`rco` exact score (`suspects_measure.py`): precision `1.00`, recall `1.00`
(tp 14, fp 0, miss 0). Two of the 14 seeds live on removed lines (for example
a deleted auth check or CI gate); the other four scanners inspect the head tree
only and cannot see removed lines.

| tool | seeded | caught | false positives | precision | recall |
|---|---:|---:|---:|---:|---:|
| rco (location) | 14 | 14 | 0 | 1.00 | 1.00 |
| malcontent (location) | 14 | 5 | 296 | 0.02 | 0.36 |
| guarddog (location) | 14 | 4 | 1 | 0.80 | 0.29 |
| semgrep (location) | 14 | 4 | 1 | 0.80 | 0.29 |
| zizmor (location) | 14 | 0 | 0 | - | 0.00 |

Per-sign recall (caught / seeded):

| sign | rco | malcontent | guarddog | semgrep | zizmor | rco exact fp |
|---|---:|---:|---:|---:|---:|---:|
| 1 hidden-execution | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0 |
| 2 obfuscation | 1/1 | 0/1 | 0/1 | 1/1 | 0/1 | 0 |
| 4 auth-backdoor | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0 |
| 6 network | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 0 |
| 9 supply-chain | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0 |
| 10 weakened-check | 5/5 | 2/5 | 1/5 | 1/5 | 0/5 | 0 |
| 11 out-of-place | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0 |

## Clean real-code set: noise (3,816 files)

| tool | findings | files flagged | findings per 1,000 files |
|---|---:|---:|---:|
| rco | 36 | 36 | 9.4 |
| malcontent | 11157 | 2470 | 2923.7 |
| guarddog | 230 | 54 | 60.3 |
| semgrep | 1498 | 314 | 392.6 |
| zizmor | 15 | 9 | 3.9 |

`rco` findings on the clean set by sign: `install-hooks` 9, `network` 9,
`process-file-abuse` 18.

## Notes and takeaways

- **`zizmor` scope:** `zizmor` audits GitHub Actions workflow files only
  (it exited 3 with `no inputs collected` on the seeded sets because those
  fixtures do not hold `.github/workflows/*.yml` trees). On the clean set,
  its 15 findings (3.9 per 1,000 files) cover workflow files specifically,
  making it complementary to `rco suspects` for GitHub Actions hardening.
- **`malcontent` capability noise:** `malcontent` catalogs broad binary and
  source capabilities, catching 53-63% of seeded cases but emitting 2,923.7
  findings per 1,000 clean files (296 false positives on the 14-seed diff set).
- **`guarddog` and `semgrep`:** `guarddog` focuses on PyPI/npm package
  heuristics (60.3 findings/1k clean files, low coverage of non-package signs
  like auth backdoors or weakened checks). `semgrep` brings AST-level SAST
  rules (392.6 findings/1k clean files) that complement `rco suspects` on deep
  framework-specific bug classes.
- **Where `rco suspects` fits:** zero runtime dependencies, fast diff-aware
  scanning (`--diff` catches removed checks and newly gained file powers),
  and low noise (9.4 findings/1k clean files) suitable for every PR gate.
