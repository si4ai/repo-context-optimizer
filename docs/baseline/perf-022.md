# rco release/0.2.2 speed pass: wall time and peak memory before and after

Measured on 2026-12-04 (America/Los_Angeles). Only measured numbers are in this file. Raw rows:
`docs/baseline/perf-022-raw.jsonl` (482 rows).

## What was measured

- before: release/0.2.2 at `fabd7a1831e1` (installed as a wheel in its own virtualenv). after: the
  same tip plus the six speed commits of this change, `15b0131bfae7` (installed editable in a second
  virtualenv). No PYTHONPATH was set for either.
- Python 3.13.5, 8 CPUs. One box shared with other agents: the load average read while each sample
  ran is in the raw rows (`load`), from 1.2 to 7.9. Treat differences under about 10 percent as
  noise.
- Pinned repositories, each at its checked-out HEAD: ripgrep `3e85c6c148fd`, cli `aec38089147a`,
  vite `7d0c054f41ba`, the-mill `f6daf9850f8c`, django `c896b3e536e5`, guava `cdb3863e02e9`,
  laravel-framework `1f4b7cde51ba`, rubocop `66964fd16b3e`.
- Each rco command gets its own facts database through `RCO_FACTS_DB`. Commands (`BASE` is HEAD~3 of
  the repository, `HEAD~1` for the-mill):
  - `map`: `rco map`
  - `tests`: `rco tests BASE HEAD`
  - `diff`: `rco diff BASE HEAD`
  - `merge_check`: `rco merge-check pf-br --onto pf-onto` (pf-br is BASE plus one comment-only
    commit with a fixed date; pf-onto is HEAD)
  - `forest`: `rco forest`
  - `preload`: `rco map --preload`
- Facts store state: `cold` has no facts database and no `.rco` directory. `warm_same` repeats the
  command on a database filled by one untimed run of that command. `warm_change` starts from a
  database that holds only BASE (filled by an untimed `rco map --preload BASE`).
- Repetitions per cell (the `n` column, before/after): 3 for ripgrep and cli, 2 for vite, the-mill
  and django, 1 for the larger repositories. Before and after run one after the other per
  repository, not interleaved.
- wall: `time.perf_counter` around process start and `os.wait4`. Peak RSS: `ru_maxrss` from `wait4`
  (the largest process, including waited workers).
- Output: the sha256 of stdout is the same before and after in every row listed here. A command that
  finds changes exits 1 on both sides (`diff`, and `map` when the store holds an older commit); that
  is marked in the output column.

## Results

Wall seconds are the median with the minimum and maximum in brackets. Peak MB is the largest of the
samples.

| repo | command | facts store | n | before wall s (median, min-max) | after wall s | change | before peak MB | after peak MB | output |
|---|---|---|---|---|---|---|---|---|---|
| ripgrep | map | cold | 3/3 | 1.24 (1.23-1.31) | 1.21 (1.19-1.26) | -2% | 62 | 64 | identical |
| ripgrep | map | warm_same | 3/3 | 1.06 (1.06-1.10) | 0.97 (0.95-1.02) | -9% | 60 | 63 | identical |
| ripgrep | map | warm_change | 3/3 | 1.87 (1.79-1.91) | 1.15 (1.09-1.18) | -39% | 57 | 61 | identical |
| ripgrep | tests | cold | 3/3 | 1.63 (1.61-1.63) | 1.65 (1.58-1.68) | +1% | 58 | 60 | identical |
| ripgrep | tests | warm_same | 3/3 | 1.27 (1.26-1.45) | 1.35 (1.34-1.41) | +6% | 58 | 60 | identical |
| ripgrep | tests | warm_change | 3/3 | 1.63 (1.61-1.64) | 1.62 (1.60-1.69) | -1% | 58 | 59 | identical |
| ripgrep | diff | cold | 3/3 | 0.70 (0.67-0.73) | 0.66 (0.65-0.72) | -5% | 40 | 38 | identical |
| ripgrep | diff | warm_same | 3/3 | 0.34 (0.31-0.34) | 0.30 (0.29-0.32) | -10% | 37 | 36 | identical |
| ripgrep | diff | warm_change | 3/3 | 0.87 (0.81-0.87) | 0.37 (0.35-0.40) | -57% | 40 | 37 | identical |
| ripgrep | merge_check | cold | 3/3 | 0.94 (0.91-0.99) | 0.73 (0.71-0.73) | -22% | 39 | 39 | identical |
| ripgrep | merge_check | warm_same | 3/3 | 0.41 (0.39-0.42) | 0.37 (0.34-0.38) | -11% | 37 | 38 | identical |
| ripgrep | merge_check | warm_change | 3/3 | 0.79 (0.77-0.82) | 0.43 (0.42-0.44) | -45% | 39 | 38 | identical |
| ripgrep | forest | cold | 3/3 | 2.58 (2.58-2.75) | 2.12 (2.07-2.22) | -18% | 41 | 41 | identical |
| ripgrep | forest | warm_same | 3/3 | 1.47 (1.39-1.49) | 1.39 (1.38-1.45) | -6% | 39 | 39 | identical |
| ripgrep | forest | warm_change | 3/3 | 1.84 (1.78-1.98) | 1.67 (1.61-1.73) | -9% | 41 | 40 | identical |
| ripgrep | preload | cold | 3/3 | 3.35 (3.12-3.36) | 2.43 (2.25-2.58) | -27% | 40 | 61 | identical |
| ripgrep | preload | warm_same | 3/3 | 0.22 (0.20-0.23) | 0.18 (0.18-0.20) | -17% | 32 | 32 | identical |
| ripgrep | preload | warm_change | 3/3 | 2.31 (2.24-2.44) | 1.65 (1.63-1.71) | -29% | 40 | 42 | identical |
| cli | map | cold | 3/3 | 1.89 (1.87-2.03) | 1.83 (1.75-1.84) | -3% | 217 | 226 | identical |
| cli | map | warm_same | 3/3 | 0.70 (0.70-0.72) | 0.62 (0.60-0.63) | -12% | 79 | 86 | identical |
| cli | map | warm_change | 3/3 | 0.84 (0.80-0.89) | 0.72 (0.69-0.74) | -14% | 61 | 76 | identical |
| cli | tests | cold | 3/3 | 4.09 (4.05-4.16) | 1.23 (1.21-1.30) | -70% | 172 | 49 | identical |
| cli | tests | warm_same | 3/3 | 0.65 (0.64-0.72) | 0.57 (0.57-0.58) | -13% | 47 | 49 | identical |
| cli | tests | warm_change | 3/3 | 3.88 (3.74-3.97) | 1.23 (1.19-1.29) | -68% | 172 | 49 | identical |
| cli | diff | cold | 3/3 | 0.38 (0.36-0.40) | 0.34 (0.34-0.35) | -11% | 51 | 51 | identical |
| cli | diff | warm_same | 3/3 | 0.28 (0.27-0.33) | 0.25 (0.25-0.27) | -10% | 51 | 51 | identical |
| cli | diff | warm_change | 3/3 | 0.37 (0.36-0.38) | 0.30 (0.29-0.32) | -18% | 51 | 51 | identical |
| cli | merge_check | cold | 3/3 | 0.58 (0.58-0.65) | 0.53 (0.53-0.55) | -8% | 53 | 53 | identical |
| cli | merge_check | warm_same | 3/3 | 0.46 (0.46-0.47) | 0.43 (0.43-0.44) | -7% | 53 | 53 | identical |
| cli | merge_check | warm_change | 3/3 | 0.59 (0.54-0.61) | 0.49 (0.48-0.50) | -17% | 53 | 53 | identical |
| cli | forest | cold | 3/3 | 4.34 (4.21-4.35) | 2.01 (1.98-2.09) | -54% | 77 | 77 | identical |
| cli | forest | warm_same | 3/3 | 0.68 (0.65-0.73) | 0.62 (0.61-0.64) | -9% | 78 | 78 | identical |
| cli | forest | warm_change | 3/3 | 1.45 (1.43-1.61) | 0.66 (0.65-0.72) | -55% | 78 | 78 | identical |
| cli | preload | cold | 3/3 | 11.02 (10.98-11.19) | 5.03 (4.86-5.15) | -54% | 73 | 217 | identical |
| cli | preload | warm_same | 3/3 | 0.29 (0.29-0.29) | 0.28 (0.28-0.28) | -4% | 56 | 57 | identical |
| cli | preload | warm_change | 3/3 | 0.58 (0.53-0.64) | 0.55 (0.54-0.56) | -6% | 58 | 59 | identical |
| vite | map | cold | 2/2 | 1.47 (1.42-1.53) | 1.40 (1.37-1.42) | -5% | 132 | 150 | identical |
| vite | map | warm_same | 2/2 | 0.69 (0.68-0.69) | 0.60 (0.60-0.60) | -12% | 69 | 88 | identical |
| vite | map | warm_change | 2/2 | 1.42 (1.34-1.50) | 0.71 (0.69-0.73) | -50% | 56 | 77 | identical |
| vite | tests | cold | 2/2 | 1.69 (1.53-1.86) | 0.85 (0.85-0.85) | -50% | 78 | 40 | identical |
| vite | tests | warm_same | 2/2 | 0.50 (0.49-0.50) | 0.51 (0.50-0.51) | +1% | 36 | 38 | identical |
| vite | tests | warm_change | 2/2 | 1.58 (1.56-1.60) | 0.90 (0.87-0.92) | -43% | 78 | 40 | identical |
| vite | diff | cold | 2/2 | 0.78 (0.77-0.80) | 0.74 (0.73-0.75) | -6% | 41 | 41 | identical |
| vite | diff | warm_same | 2/2 | 0.44 (0.44-0.44) | 0.44 (0.44-0.44) | -1% | 40 | 40 | identical |
| vite | diff | warm_change | 2/2 | 0.79 (0.77-0.80) | 0.48 (0.47-0.49) | -39% | 41 | 41 | identical |
| vite | merge_check | cold | 2/2 | 1.09 (1.08-1.10) | 1.15 (1.11-1.18) | +5% | 45 | 45 | identical |
| vite | merge_check | warm_same | 2/2 | 0.74 (0.74-0.74) | 0.83 (0.82-0.85) | +13% | 44 | 44 | identical |
| vite | merge_check | warm_change | 2/2 | 1.05 (1.04-1.06) | 0.78 (0.77-0.79) | -26% | 45 | 44 | identical |
| vite | forest | cold | 2/2 | 2.28 (2.21-2.35) | 1.53 (1.49-1.58) | -33% | 71 | 67 | identical |
| vite | forest | warm_same | 2/2 | 0.64 (0.63-0.65) | 0.60 (0.58-0.61) | -7% | 61 | 61 | identical |
| vite | forest | warm_change | 2/2 | 1.24 (1.22-1.26) | 0.67 (0.64-0.70) | -46% | 71 | 61 | identical |
| vite | preload | cold | 2/2 | 8.71 (8.67-8.76) | 6.57 (6.48-6.66) | -25% | 53 | 124 | identical |
| vite | preload | warm_same | 2/2 | 0.25 (0.25-0.25) | 0.28 (0.25-0.30) | +11% | 42 | 43 | identical |
| vite | preload | warm_change | 2/2 | 1.21 (1.21-1.22) | 0.61 (0.59-0.64) | -50% | 44 | 48 | identical |
| the-mill | map | cold | 2/2 | 2.77 (2.72-2.82) | 2.05 (2.05-2.05) | -26% | 97 | 102 | identical |
| the-mill | map | warm_same | 2/2 | 0.67 (0.65-0.69) | 0.64 (0.62-0.66) | -5% | 65 | 76 | identical |
| the-mill | map | warm_change | 2/2 | 4.02 (3.98-4.06) | 1.76 (1.71-1.81) | -56% | 82 | 77 | identical (exit 1) |
| the-mill | tests | cold | 2/2 | 4.38 (4.35-4.40) | 3.78 (3.74-3.83) | -14% | 80 | 64 | identical |
| the-mill | tests | warm_same | 2/2 | 2.37 (2.34-2.39) | 2.66 (2.56-2.76) | +13% | 61 | 62 | identical |
| the-mill | tests | warm_change | 2/2 | 4.40 (4.33-4.48) | 3.99 (3.97-4.02) | -9% | 80 | 64 | identical |
| the-mill | diff | cold | 2/2 | 3.57 (3.55-3.59) | 3.95 (3.80-4.10) | +11% | 68 | 68 | identical (exit 1) |
| the-mill | diff | warm_same | 2/2 | 0.58 (0.55-0.62) | 0.57 (0.56-0.58) | -2% | 54 | 53 | identical (exit 1) |
| the-mill | diff | warm_change | 2/2 | 3.80 (3.68-3.92) | 3.35 (3.25-3.44) | -12% | 68 | 67 | identical (exit 1) |
| the-mill | merge_check | cold | 2/2 | 3.98 (3.95-4.01) | 4.31 (4.27-4.36) | +8% | 69 | 68 | identical |
| the-mill | merge_check | warm_same | 2/2 | 0.94 (0.94-0.95) | 0.92 (0.91-0.93) | -3% | 63 | 63 | identical |
| the-mill | merge_check | warm_change | 2/2 | 4.44 (4.42-4.45) | 3.85 (3.72-3.98) | -13% | 68 | 68 | identical |
| the-mill | forest | cold | 2/2 | 3.74 (3.56-3.92) | 2.04 (1.98-2.10) | -46% | 71 | 62 | identical |
| the-mill | forest | warm_same | 2/2 | 0.68 (0.66-0.69) | 0.63 (0.60-0.66) | -7% | 57 | 57 | identical |
| the-mill | forest | warm_change | 2/2 | 3.53 (3.44-3.62) | 1.62 (1.60-1.64) | -54% | 72 | 58 | identical |
| the-mill | preload | cold | 2/2 | 8.03 (8.00-8.07) | 3.96 (3.95-3.97) | -51% | 69 | 87 | identical |
| the-mill | preload | warm_same | 2/2 | 0.32 (0.31-0.33) | 0.34 (0.31-0.36) | +5% | 51 | 52 | identical |
| the-mill | preload | warm_change | 2/2 | 4.63 (4.60-4.67) | 2.09 (2.09-2.10) | -55% | 68 | 57 | identical |
| django | map | cold | 2/2 | 7.07 (7.04-7.11) | 3.89 (3.81-3.98) | -45% | 214 | 223 | identical |
| django | map | warm_same | 1/1 | 2.26 (2.26-2.26) | 1.73 (1.73-1.73) | -23% | 169 | 188 | identical |
| django | map | warm_change | 2/2 | 2.45 (2.40-2.51) | 2.09 (2.05-2.12) | -15% | 146 | 174 | identical (exit 1) |
| django | tests | cold | 2/2 | 23.04 (22.90-23.19) | 14.33 (14.32-14.35) | -38% | 299 | 231 | identical |
| django | tests | warm_same | 1/1 | 19.74 (19.74-19.74) | 4.14 (4.14-4.14) | -79% | 278 | 218 | identical |
| django | tests | warm_change | 2/2 | 23.29 (23.05-23.53) | 14.55 (14.17-14.93) | -38% | 299 | 232 | identical |
| django | diff | cold | 2/2 | 0.88 (0.87-0.88) | 0.88 (0.85-0.91) | -0% | 81 | 81 | identical (exit 1) |
| django | diff | warm_same | 1/1 | 0.51 (0.51-0.51) | 0.49 (0.49-0.49) | -4% | 78 | 78 | identical (exit 1) |
| django | diff | warm_change | 2/2 | 0.94 (0.92-0.96) | 0.67 (0.65-0.70) | -29% | 81 | 80 | identical (exit 1) |
| django | forest | cold | 2/2 | 6.78 (6.78-6.78) | 3.74 (3.72-3.76) | -45% | 134 | 134 | identical |
| django | forest | warm_same | 1/1 | 1.72 (1.72-1.72) | 1.54 (1.54-1.54) | -11% | 121 | 121 | identical |
| django | forest | warm_change | 2/2 | 3.10 (3.03-3.16) | 1.84 (1.81-1.87) | -41% | 134 | 123 | identical |
| django | preload | cold | 2/2 | 51.77 (51.22-52.32) | 44.58 (41.80-47.37) | -14% | 117 | 154 | identical |
| django | preload | warm_same | 1/1 | 0.60 (0.60-0.60) | 0.81 (0.81-0.81) | +36% | 98 | 99 | identical |
| django | preload | warm_change | 2/2 | 1.51 (1.51-1.52) | 1.60 (1.56-1.64) | +6% | 99 | 102 | identical |
| guava | map | cold | 1/1 | 8.96 (8.96-8.96) | 9.00 (9.00-9.00) | +1% | 451 | 498 | identical |
| guava | map | warm_same | 1/1 | 6.14 (6.14-6.14) | 1.20 (1.20-1.20) | -80% | 330 | 161 | identical |
| guava | map | warm_change | 1/1 | 14.31 (14.31-14.31) | 3.94 (3.94-3.94) | -72% | 327 | 165 | identical (exit 1) |
| guava | tests | cold | 1/1 | 16.83 (16.83-16.83) | 16.62 (16.62-16.62) | -1% | 278 | 281 | identical |
| guava | tests | warm_same | 1/1 | 6.84 (6.84-6.84) | 1.65 (1.65-1.65) | -76% | 282 | 84 | identical |
| guava | tests | warm_change | 1/1 | 17.64 (17.64-17.64) | 6.39 (6.39-6.39) | -64% | 278 | 89 | identical |
| guava | forest | cold | 1/1 | 24.92 (24.92-24.92) | 10.18 (10.18-10.18) | -59% | 106 | 107 | identical |
| guava | forest | warm_same | 1/1 | 8.63 (8.63-8.63) | 1.24 (1.24-1.24) | -86% | 92 | 94 | identical |
| guava | forest | warm_change | 1/1 | 22.23 (22.23-22.23) | 3.86 (3.86-3.86) | -83% | 106 | 97 | identical |
| guava | preload | cold | 1/1 | 34.16 (34.16-34.16) | 14.29 (14.29-14.29) | -58% | 89 | 406 | identical |
| guava | preload | warm_same | 1/1 | 0.70 (0.70-0.70) | 0.63 (0.63-0.63) | -10% | 87 | 88 | identical |
| guava | preload | warm_change | 1/1 | 23.51 (23.51-23.51) | 3.76 (3.76-3.76) | -84% | 88 | 91 | identical |
| laravel-framework | map | cold | 1/1 | 7.90 (7.90-7.90) | 6.76 (6.76-6.76) | -14% | 388 | 419 | identical |
| laravel-framework | map | warm_same | 1/1 | 9.52 (9.52-9.52) | 1.43 (1.43-1.43) | -85% | 335 | 180 | identical |
| laravel-framework | map | warm_change | 1/1 | 11.28 (11.28-11.28) | 5.78 (5.78-5.78) | -49% | 336 | 179 | identical (exit 1) |
| laravel-framework | tests | cold | 1/1 | 13.21 (13.21-13.21) | 10.64 (10.64-10.64) | -19% | 294 | 299 | identical |
| laravel-framework | tests | warm_same | 1/1 | 9.95 (9.95-9.95) | 1.24 (1.24-1.24) | -88% | 269 | 85 | identical |
| laravel-framework | tests | warm_change | 1/1 | 10.95 (10.95-10.95) | 7.87 (7.87-7.87) | -28% | 295 | 92 | identical |
| laravel-framework | forest | cold | 1/1 | 37.26 (37.26-37.26) | 20.56 (20.56-20.56) | -45% | 117 | 115 | identical |
| laravel-framework | forest | warm_same | 1/1 | 15.21 (15.21-15.21) | 1.51 (1.51-1.51) | -90% | 98 | 98 | identical |
| laravel-framework | forest | warm_change | 1/1 | 35.58 (35.58-35.58) | 5.66 (5.66-5.66) | -84% | 117 | 102 | identical |
| laravel-framework | preload | cold | 1/1 | 47.39 (47.39-47.39) | 26.57 (26.57-26.57) | -44% | 103 | 324 | identical |
| laravel-framework | preload | warm_same | 1/1 | 0.54 (0.54-0.54) | 0.56 (0.56-0.56) | +5% | 89 | 89 | identical |
| laravel-framework | preload | warm_change | 1/1 | 33.03 (33.03-33.03) | 5.20 (5.20-5.20) | -84% | 103 | 92 | identical |
| rubocop | map | cold | 1/1 | 3.90 (3.90-3.90) | 3.54 (3.54-3.54) | -9% | 228 | 235 | identical |
| rubocop | map | warm_same | 1/1 | 5.20 (5.20-5.20) | 0.66 (0.66-0.66) | -87% | 210 | 86 | identical |
| rubocop | map | warm_change | 1/1 | 6.56 (6.56-6.56) | 1.63 (1.63-1.63) | -75% | 204 | 82 | identical (exit 1) |
| rubocop | tests | cold | 1/1 | 5.35 (5.35-5.35) | 5.27 (5.27-5.27) | -1% | 194 | 198 | identical |
| rubocop | tests | warm_same | 1/1 | 5.26 (5.26-5.26) | 0.81 (0.81-0.81) | -85% | 194 | 63 | identical |
| rubocop | tests | warm_change | 1/1 | 5.63 (5.63-5.63) | 2.71 (2.71-2.71) | -52% | 194 | 67 | identical |
| rubocop | forest | cold | 1/1 | 11.38 (11.38-11.38) | 7.43 (7.43-7.43) | -35% | 66 | 66 | identical |
| rubocop | forest | warm_same | 1/1 | 5.29 (5.29-5.29) | 0.62 (0.62-0.62) | -88% | 64 | 64 | identical |
| rubocop | forest | warm_change | 1/1 | 10.95 (10.95-10.95) | 1.71 (1.71-1.71) | -84% | 66 | 66 | identical |
| rubocop | preload | cold | 1/1 | 14.78 (14.78-14.78) | 8.04 (8.04-8.04) | -46% | 58 | 194 | identical |
| rubocop | preload | warm_same | 1/1 | 0.30 (0.30-0.30) | 0.32 (0.32-0.32) | +5% | 56 | 56 | identical |
| rubocop | preload | warm_change | 1/1 | 10.39 (10.39-10.39) | 1.66 (1.66-1.66) | -84% | 57 | 59 | identical |

## Caveats

- Small repositories (ripgrep, vite) run a few seconds at most, so a change of a few percent is
  inside the noise. The load average was not constant between the before and after runs.
- `warm_same` rows for `map` on large repositories can reflect disk caching between runs; the store
  is warm but the working tree reads are not counted separately.
- Peak RSS can rise where work moves to worker processes: the largest single process is reported,
  and the pool is created while the parent holds its own memory.
- Repositories with one repetition per cell (the larger ones) have no spread to read; do not compare
  a single row at under about 10 percent.
- Untested here: Windows, macOS, `RCO_WORKERS` values other than the default, and repositories in
  Swift, C# and Kotlin (they use the same per-file facts as PHP, Ruby and Java, which the unit tests
  cover).
