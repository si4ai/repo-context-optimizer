# rco vs grep, git and ctags at `3665ac360ffc`

Every command, flag and folded-in job of release/0.1.9, run on rco's own tree, before bug cards 1406 to 1409 were fixed. Superseded by the rerun at `30d1562390e3`: [rel019-30d1562-vs-grep.md](rel019-30d1562-vs-grep.md). Both measure output size per command, not task cost.

All numbers: rco at **`3665ac360ffc`** (release/0.1.9 tip when the run started, 2026-11-30), repo = rco's own tree at that sha.
Tokens = tiktoken **cl100k_base** of everything the sequence prints to stdout (rco's stderr status line not counted).
rco time: **cold** = fresh `RCO_FACTS_DB`, **warm** = same sequence again. grep time = first run (second run is the same +/-1 ms).
The answered column is checked against ground truth (AST of the files, `git merge-tree`, or a mutant test run), not judged by eye.
Open-PR heads pinned at fetch time: #141 `90bca3b`, #148 `5ed36d8`, #154 `fef8753`, #157 `ada4953`.
The harness, raw outputs and ground-truth files of this run are kept outside the repo; the exact sequence of each row is in the table.

## Table

| row (code name today to decided name; old command it replaces) | task | rco cold / warm | rco tok | grep/git sequence | grep time | grep tok | answered? rco / grep | winner |
|---|---|---|---:|---|---|---:|---|---|
| `map --for` (old `pack --for`) | context to edit `measure/baseline.py` | 2.01 / 0.63 s | 14,850 | `grep -nE '^(from\|import) '` the file, then `grep -nE '^\s*(def\|class) '` its 10 in-repo imports | 0.005 s | 4,012 | yes (10/10 files) / yes (9/10; the 10th, `rco/__init__.py`, has no defs) | **grep** (3.7x fewer tokens) |
| `map --list PATH` | every node in `core/maplookup.py` | 1.32 / 0.54 s | 1,240 | `grep -nE '^\s*(def\|class) ' file` | 0.003 s | 186 | 12/13 (skips nested `go`) / 13/13 | **grep** |
| `map --list KIND` | every class in the repo | 1.36 / 0.57 s | 15,516 | `git grep -nE '^\s*class ' -- '*.py'` | 0.011 s | 2,297 | 138 nodes (all langs) / 167 lines (AST says 158 py classes; grep has ~9 false hits) | **grep** on tokens; rco cleaner |
| `map --search` tree_hash | find a name | 1.48 / 0.62 s | 128 | `git grep -n -F tree_hash` | 0.008 s | 10,545 | yes / yes (118 lines) | **rco** (82x) |
| `map --search` module_hash | " | 1.49 / 0.63 s | 107 | " | 0.007 s | 9,470 | yes / yes | **rco** (89x) |
| `map --search` build_map | " | 1.43 / 0.60 s | 140 | " | 0.006 s | 2,216 | yes / yes | **rco** (16x) |
| `map --search` StoreConflict | " | 1.49 / 0.56 s | 33 | " | 0.006 s | 674 | yes / yes | **rco** (20x) |
| `map --search` "rco map" | " | 1.27 / 0.55 s | 355 | " | 0.006 s | 4,848 | 2 nodes / 97 lines (docs) | rco on tokens, but a person asking this wanted the docs |
| `map --search` line_begin, "adapter pattern" | " | ~1.3 / 0.55 s | 1 | " | 0.006 s | 0 | both empty (true: not at this sha) | tie |
| `map --search` "concept classifier", "prose queue", "extractor version" | prose/concept query | ~1.3 / 0.59 s | 1 each | " | 0.006 s | 57 / 416 / 136 | **rco empty** / grep finds 2 / 7 / 4 lines (README, design docs, `build.py`, `update.py`) | **grep** - the gap first seen at 8463021 is still there |
| `map --get NAME` | where is `build_map` and its signature | 1.32 / 0.54 s | 55 | `git grep -nE '^\s*(def\|class) build_map\b'` | 0.028 s | 64 | **partial: sig + doc, no file or line** / yes (`src/rco/core/build.py:114` + sig) | **grep** |
| `update` (old update job, to `map --preload` card 1403) | fill the store ahead | 1.92 / 0.15 s | 1,364 | `ctags -R -f tags src tests` | 0.032 s | 3 | publishes `.rco/rco.db`, but **`map` after `update` is no faster: 1.22-1.28 s vs 1.27-1.47 s with no store, even sharing update's facts DB** - `map` doesn't read what `update` wrote; the warm-up that helps is `map`'s own facts cache (1.25 to 0.56 s) / ctags index built | grep/ctags; and `update` gives `map` no speedup today |
| `tree --for PATH` | outline the module owning `maplookup.py` | 0.23 / 0.20 s | 10,585 | `grep -nE '^\s*(def\|class) ' src/rco/core/*.py` | 0.003 s | 6,119 | public API only (185/264 defs; rest are `_private`/nested) / 264/264 | **grep** on tokens; rco adds sigs/docs, drops privates by design |
| `tree` | outline whole repo | 0.56 / 0.21 s | 110,853 | `ctags -x -R src tests` | 0.026 s | 98,703 | 1,704/2,499 py defs (all public top-level) / 2,262 | ~tie (grep 11% fewer) |
| `forest` | what does `core` depend on, who uses it | 0.88 / 0.24 s | 10,519 | two `git grep` import counts | 0.127 s | 457 | same dependency and user sets | **grep** for one module (rco prints all modules) |
| `diff BASE HEAD` | contract changes of 587cb33 | 0.92 / 0.20 s | 2,866 | `git diff -U0 \| grep -E '^[-+]\s*(def\|class) \|^[-+]NAME[:=]'` | 0.003 s | 122 | 6/6 src changes + callers (+32 rows of noise from a test-file rename) / 4/6 (misses `Query.op`, `Query.arg`) | rco answers; grep 23x cheaper but misses fields |
| `diff --staged` | same change staged | 0.93 / 0.23 s | 2,867 | `git diff --cached -U0 \| grep ...` | 0.004 s | 122 | same as above | same |
| `diff --worktree` | same change unstaged, renamed test untracked | 0.92 / 0.21 s | 2,870 | `git diff -U0 \| grep ...` + `git ls-files --others \| xargs grep def` | 0.008 s | 592 | same | same |
| `affected` to `tests` | which tests to run for 587cb33 | 1.02 / 0.27 s | 788 | `git diff --name-only` + `rg -l` importers of each changed module in `tests/` | 0.021 s | 37 | both include the one file a mutant run fails (`tests/core/test_maplookup.py`, 11 failures, 1,046 pass); **rco selects 45 of 129 test files, grep 2** | **grep** (precision); rco is the safe superset |
| `affected --list` | same, paths only | 1.01 / 0.27 s | 311 | the `rg -l` step | 0.017 s | 14 | same | **grep** |
| `affected --staged` | staged | 0.99 / 0.32 s | 311 | same with `--cached` | 0.019 s | 7 | yes / yes | **grep** |
| `affected --worktree` | unstaged + untracked | 1.18 / 0.37 s | 311 | same with worktree | 0.022 s | 7 | yes / yes (rg sees untracked; `git grep` would miss it) | **grep** |
| `affected --ignore GLOB` | CHANGELOG-only commit 6693893 | 0.76 / 0.23 s | 1 | `git diff --name-only \| grep -v CHANGELOG.md` | 0.004 s | 0 | both: nothing to run | tie |
| `affected` (no --ignore) | same commit | 0.62 / 0.30 s | 8 | `git diff --name-only` + `git grep -l CHANGELOG tests` | 0.007 s | 12 | both: `tests/ci/test_affected.py` | tie |
| `live --schema` to `verify` | pg_dump-style dump vs code (fixture: 1 table added, 1 dropped, 1 column added) | 0.16 / 0.14 s | 121 | `diff db/schema.sql dump.sql` | 0.002 s | 282 | **3/3** / diff is all noise (format differs); a person can't read the 3 drifts off it | **rco** |
| `live --openapi` to `verify` | OpenAPI vs Flask routes (1 missing, 1 extra) | 0.16 / 0.16 s | 104 | grep paths in JSON + grep `@app.route` | 0.004 s | 52 | **2/2** / yes by comparing two short lists by eye | rco answers directly; grep cheaper |
| `live --help-text` to `verify` | `rco map --help` vs code | 0.68 / 0.34 s | 266 | grep flags in help + grep `"--x"` in `commands/map.py`, `common.py` | 0.128 s | 101 | **wrong: all 7 real flags reported "missing"** (doesn't see flags in `commands/*.py`) / correct: lists match | **grep** |
| `merge-check BR --onto` (old `triage`) | will #148 merge onto release? | 2.70 / 0.55 s | 43,100 | `git merge-tree --write-tree --name-only REL BR` | 0.004 s | 4 | **says not clean** (2 workflow files both sides touched) - git merges it cleanly / correct (exit 0) | **git** |
| `merge-check BR... --base --head` (old `notice`) | do open #141/#154/#157 use what #148 changed? | 2.98 / 0.81 s | 28,662 | `git diff -U0 \| grep def` on #148, then `git diff ... \| grep -w` those names in each branch | 0.021 s | 211 | both: none use them (rco also flags #157 file overlap) | **grep** (136x fewer tokens), same answer |
| `merge-check --order` (old `plan`) | safe order for #141 #148 #154 #157 | 10.89 / 3.30 s | 74,852 | `git merge-tree` loop over pairs | 0.019 s | 120 | **wrong: reports a cycle 148/154/157 "merge together"**; truth (sequential merge-tree onto release): those three merge cleanly in any order, only #141 conflicts (4 files, with release itself) / gets the 4 files and that only #141 conflicts, but blames the pairs, not release | **git** |
| `baseline --last N` (old `replay --last`) | rco savings, last 10 code commits | 4.55 / 2.04 s | 564 | hand: `git show` every changed file of each commit \| wc -c | 0.164 s | 3 | yes (estimate) / only the no-rco side (bytes) | rco-only job |
| `baseline --since` (old `replay --since`, old `metrics summary`) | same since 2026-11-29 (32 commits) | 10.34 / 5.32 s | 1,345 | same loop | 0.455 s | 4 | yes / no-rco side only | rco-only job |
| `baseline --grep` (old `replay --grep`) | the grep+ctags estimate | 0.72 / 0.77 s | 559 | - | - | - | yes | - |
| `baseline --pr N` (old `metrics measure --pr`) | #148 | 1.76 / 0.67 s | 306 | `git diff --name-only base head` + `git show` files \| wc -c | 0.017 s | 3 | yes **with PR_BASE/PR_HEAD set**; via the GitHub API it failed ("no merge-base") because the PR moved after the fetch / no-rco side only | rco-only job |
| `init` | set up a repo | 0.13 s | ~40 | - (no grep equivalent) | - | - | writes rco.toml + workflow; **workflow still calls `rco affected`, `rco drift`, `rco update`; hook calls `rco update`** (cards 1398/1401/1403 not landed) | - |

## Where rco wins
- `map --search` for identifiers: 16-89x fewer tokens than `git grep`, same definitions found.
- `verify --schema`: the only way to read drift out of a real dump; `diff` is noise.
- `diff`: the only sequence that catches field changes (`Query.op/arg`) and names callers.
- `baseline`: rco-only job (no grep sequence produces the rco side).

## Where grep/git wins or ties (honest)
- Wall time: grep/git is 0.002-0.13 s on every row; rco is 0.15-11 s cold, 0.14-3.3 s warm.
- Tokens: grep is smaller on `map --for` (3.7x), `map --list`, `tree --for`, `forest`, `affected*`, all three `merge-check` jobs (up to 10,000x).
- Correctness: grep/git is right and rco is wrong on `merge-check --onto` (false "not clean"), `merge-check --order` (false cycle), `verify --help-text` (7 false "missing"), `map --get` (no location), and prose queries in `map --search` (empty).

## The `map --search` prose gap
At 8463021 (o200k_base): "concept classifier", "prose queue", "extractor version" to rco 0 nodes, grep 2 / 7 / 4 matches ("adapter pattern" was empty for both). At **3665ac360ffc**: unchanged - rco 0 nodes for all three, grep 2 / 7 / 4 lines. The gap is still there: `--search` matches node names only (card 1391), so concept or prose queries need grep.

## Bugs found by this run

Fixed on release/0.1.9 since this run: 1407 (PR #163), 1408 (PR #164), 1409 (PR #166), 1406 (PR #162), 1401 (PR #178). Open: 1403 follow-up.
1. `merge-check --order` (card 1406): each branch's changes are taken from the pair's merge-base, not from `merge-base(onto, branch)`, so release commits leak into #154/#157's change sets to false module deps to false cycle.
2. `merge-check --onto` (card 1407) "clean" means "no file both sides touched", not "git merges it"; it reports #148 not clean while `git merge-tree` merges it. It also prints the full notice change list (43k tokens) when only triage was asked.
3. `verify --help-text` (card 1408): subcommand flags defined in `src/rco/commands/*.py` aren't in the map, so every real flag reads "missing".
4. `map --get` returns no file/line (card 1409).
5. `update` (card 1403) warms `.rco/rco.db`, but `map` doesn't read it (map after update is just as slow, even on update's own facts DB; a second `map` is what gets fast, 1.25 to 0.56 s), which fits the SPIN finding on card 1403 (no lazy fill/read-through).
6. `init` (card 1401) still writes `affected`, `drift`, `update`; `rco_version` reports 0.1.8 on release/0.1.9.
