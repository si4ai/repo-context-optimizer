# rco 0.2.0 vs release/0.2.1: wall time and peak memory (card 1431)

Measured on 2026-12-03 (America/Los_Angeles). Only measured numbers are in this file. Raw rows: `docs/baseline/perf-021-raw.jsonl` (180 rows).

## What was measured

- before: v0.2.0, commit `6e590bd16ad2`. after: release/0.2.1 at `295444bbfefe` (rco source run with `python -m rco`, PYTHONPATH set to each checkout's `src`).
- Python 3.13.5, 8 CPUs, one box shared with other agents (load average about 1.5 to 2 while this ran). Treat differences under about 10 percent as noise.
- Pinned repositories (the same three as the first profile pass):
  - the-mill `f6daf9850f8cf3a26df21ceca609a2f8075af7b0`
  - ripgrep `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` (shallow clone)
  - vite `7d0c054f41ba1107a1d7d9ddae23930d9d6b4f8e` (shallow clone)
- Commands, each with its own facts database path set by `RCO_FACTS_DB`:
  - `map`: `rco map HEAD --repo REPO` (output to a pipe)
  - `tests`: `rco tests HEAD~5 HEAD --repo REPO --list`
  - `tests-1`: `rco tests HEAD~1 HEAD --repo REPO --list`
- cold: no facts database. warm: the same database after one untimed cold run.
- 5 timed repetitions per cell. The before and after runs alternate inside each repetition (order flips every repetition), so a load spike hits both.
- wall: `time.perf_counter` around process start and `os.wait4`. Peak RSS: `ru_maxrss` from `wait4` (the largest process, including waited workers).
- Every run exited 0. The `tests` and `tests-1` outputs are byte-identical before and after on all three repositories. The `map` output differs (as expected, the map changed between the versions): 2,078,108 to 2,078,162 bytes on the-mill, 325,423 to 325,477 on ripgrep, 1,252,884 to 1,258,921 on vite.

## Results

Wall seconds are the median with the minimum and maximum in brackets. RSS is the median in MB.

| repo | command | cache | before wall (s) | after wall (s) | wall change | before RSS | after RSS | RSS change |
|---|---|---|---|---|---|---|---|---|
| the-mill | map | cold | 3.75 (3.62-3.98) | 3.40 (3.18-3.54) | -9% | 174.4 | 185.0 | +6% |
| the-mill | map | warm | 0.83 (0.81-0.89) | 0.84 (0.82-0.89) | +1% | 138.3 | 138.4 | +0% |
| the-mill | tests | cold | 8.98 (8.75-9.36) | 8.93 (8.67-9.08) | -1% | 92.3 | 92.6 | +0% |
| the-mill | tests | warm | 6.21 (6.08-6.49) | 6.30 (6.24-6.60) | +1% | 61.8 | 62.1 | +0% |
| the-mill | tests-1 | cold | 4.71 (4.48-4.78) | 4.86 (4.53-4.96) | +3% | 80.1 | 80.2 | +0% |
| the-mill | tests-1 | warm | 2.40 (2.38-2.50) | 2.49 (2.43-2.64) | +4% | 59.7 | 59.8 | +0% |
| ripgrep | map | cold | 1.85 (1.76-2.03) | 1.44 (1.39-1.82) | -22% | 134.1 | 136.0 | +1% |
| ripgrep | map | warm | 1.20 (1.15-1.25) | 1.18 (1.17-1.26) | -1% | 133.1 | 134.4 | +1% |
| ripgrep | tests | cold | 1.60 (1.59-1.68) | 1.63 (1.61-1.66) | +2% | 61.2 | 61.4 | +0% |
| ripgrep | tests | warm | 1.29 (1.24-1.34) | 1.33 (1.31-1.40) | +3% | 61.0 | 61.5 | +1% |
| ripgrep | tests-1 | cold | 1.53 (1.47-1.60) | 1.53 (1.50-1.69) | -0% | 56.7 | 57.3 | +1% |
| ripgrep | tests-1 | warm | 1.21 (1.17-1.24) | 1.22 (1.21-1.27) | +1% | 56.7 | 57.1 | +1% |
| vite | map | cold | 2.86 (2.79-3.18) | 2.21 (2.16-2.37) | -23% | 198.9 | 207.3 | +4% |
| vite | map | warm | 1.23 (1.17-1.26) | 1.23 (1.21-1.30) | -0% | 140.2 | 138.2 | -1% |
| vite | tests | cold | 1.82 (1.78-1.84) | 1.86 (1.81-1.88) | +2% | 76.5 | 77.9 | +2% |
| vite | tests | warm | 0.70 (0.66-0.73) | 0.72 (0.70-0.91) | +3% | 34.8 | 35.1 | +1% |
| vite | tests-1 | cold | 1.52 (1.40-1.76) | 1.52 (1.47-1.64) | -0% | 74.9 | 77.1 | +3% |
| vite | tests-1 | warm | 0.47 (0.45-0.50) | 0.49 (0.48-0.52) | +5% | 34.5 | 35.5 | +3% |

## What the numbers say

- Cold `rco map` wall: the-mill -9%, ripgrep -22%, vite -23% (0.2.1 faster; the ranges of before and after do not overlap on any of the three). Warm `rco map` wall: +1%, -1%, -0%.
- `rco tests` (both ranges), cold and warm: wall within -1% to +5% on every repository, which is inside the noise above. The outputs are identical.
- Peak RSS: cold `rco map` +6% on the-mill, +4% on vite, +1% on ripgrep; every other cell between -1% and +3%.
- Caveats: one box, 5 repetitions per cell, no quiet-machine rerun. A local pytest run (about 7 minutes) overlapped part of the ripgrep and vite rows; the alternating order is what keeps it from favouring one variant. This file does not say why a number moved.
