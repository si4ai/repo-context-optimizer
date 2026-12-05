# rco tests cold time on django: 0.2.1, 0.2.2 and the card 1480 fix

Measured on 2026-12-05 (America/Los_Angeles). Only measured numbers are in this file. It is the
baseline row that pins card 1480, with `tests/ci/test_nodes_scale.py` as the check that runs in CI.

## What was measured

- Repository: django at `c896b3e536e55ca6cf55515b236ba11cfda072b0`, the pin of
  `rel-022-measure.md`. Command: `rco tests HEAD~3 HEAD`, run in the repository root.
- Cold: before each run the facts database named by `RCO_FACTS_DB` is deleted (every run has its own
  path) and so is the `.rco` directory. One run per sample, wall time of the whole command.
- Three sides, each installed in its own virtualenv with no PYTHONPATH:
  - 0.2.1: `b1a9eb1d0e5bc19206931a48b838b11beee85976`
  - 0.2.2 tip: release/0.2.3 at `96aa402630f40a6a43e5f264de11f4a12b4f1f14` (it still prints `rco 0.2.2`)
  - fixed: that tip plus the card 1480 change, installed editable
- Python 3.13, 8 CPUs, a box shared with other jobs. The load average read after each sample is
  3.0 to 3.3 in the table below. Differences under about 10 percent are noise.

## Cold wall time, seconds

Samples are listed in run order. The second set alternates the three sides, so each triple ran under
the same load.

| set | 0.2.1 | 0.2.2 tip | fixed |
|---|---|---|---|
| ship measure (`rel-022-measure.md`, 2 runs) | 18.7, 21.9 | 83.4, 85.2 | not run |
| first set (3 runs) | 26.3, 25.2, 23.1 | 110.1, 101.1, 93.5 | not run |
| alternating set (3 runs) | 24.1, 22.3, 23.6 | 88.0, 91.4, 86.7 | 20.9, 20.5, 19.6 |

Medians: 0.2.1 25.2 s and 23.6 s; 0.2.2 tip 101.1 s and 88.0 s; fixed 20.5 s.
The tip takes 3.7 to 4.0 times as long as 0.2.1 in the same set. The fixed tree takes 0.87 times as
long as 0.2.1 in the alternating set. `--cautious`, one cold run each: 84.1 s on the tip, 18.4 s on
the fixed tree.

## What it selects (unchanged)

| | test files | node ids | output bytes | output sha256 (first 16) |
|---|---|---|---|---|
| 0.2.2 tip | 261 of 641 | 1215 | 481405 | 620f85f8e2f61178 |
| fixed | 261 of 641 | 1215 | 481405 | 620f85f8e2f61178 |
| 0.2.2 tip `--cautious` | 620 of 641 | 1333 | 491086 | same bytes as fixed |
| fixed `--cautious` | 620 of 641 | 1333 | 491086 | same bytes as tip |

`tools/select_truth.py score` (89 mutations, 125 failing test files): 125 hits, 0 misses, 176 test
files selected out of a suite of 332 per mutation sum, the same record and the same selection for
every mutation before and after.

## Cause

A sampled profile (py-spy, 50 Hz, one cold run of the tip, 4415 samples) puts the time here:

- 53.7 percent: the per-test-file taint in `select_nodes` (`_effective`). Each of the 620 test files
  called `taint()` seeded with every name the change reaches (64,354 names on django, 167,496 after `_reach_direct` expands them).
  `taint()` expanded the whole seed with `_reach_direct` (25.3 percent) and, on every pass of its
  loop, built `{t.lstrip(".") for t in tainted} & fx` over it (28.4 percent). The cost per test file
  followed the size of the whole tainted set, not the few units of that file.
- 9.7 percent: `key_hits` ran one regex scan of a test file's text per plugin-table key (173,830
  scans on django, from its URL tables).
- 19.9 percent: cutting each of the 2308 Python files into units (`_parse`). A unit was walked with
  `ast.walk` about ten times, once per question asked of it (`_uses_in` six times, attributes, strings,
  imports), and `_outside` walked the whole tree again for imports.

0.2.1 did none of this: it selected test files by import reach only.

## Fix

- `taint(..., closed=True)`: a caller that already holds the expanded set grows it in place. A test
  file's taint starts from the one expansion made for the whole change, less the names that test
  drops, plus the names its keys add (`_regrow`). The fixture check walks the fixtures, not the
  taint set.
- `key_hits`: a key of word characters is a lookup in the test's token set; any other key is a
  `str.find` with a boundary check. Both give the regex's answer (the test compares them on random
  input).
- One `ast.walk` per unit, shared by `_uses_in`, the attribute, string and import passes; `_outside`
  visits statements, not every expression node.
- `pick_tests` receives the test file's own taint set instead of a copy joined with the file's
  local names.

Output is byte for byte the tip's on django, plain and `--cautious`.

## What is left

Cold time is now dominated by cutting the 2308 files (`ast.parse`, `ast.dump` and the unit pass) and,
per test file, one copy of the tainted set. The copy still makes the work per test file follow the
size of the tainted set (about 3 ms each on django), which is the next step if a larger suite needs it.
