# rco vs grep, tokens to finish the task, at `c58e3710f9a3`

The headline is **task cost**, not command output size. Output size and wall time are in the appendix, labeled as such. rco installed with `pip install -e` from a fresh clone of release/0.1.9 at **`c58e3710f9a3ce67f51261f68f4f255e8e656a08`** (merge of #192). `rco --help` lists the 9 commands: tree, diff, tests, init, verify, map, baseline, merge-check, forest. `rco --version` is **0.1.9**. `rco update` / `live` / `affected` are refused and name the new commands.
The earlier output-size runs are kept in [rel019-30d1562-vs-grep.md](rel019-30d1562-vs-grep.md) (after 1406 to 1409) and [rel019-vs-grep.md](rel019-vs-grep.md) (at `3665ac360ffc`, before those fixes).

## Method

This is a **modeled agent**, not a live agent run. Tokens are tiktoken **cl100k_base**.

- **rco:** the agent field-selects the JSON: only the keys the task needs are counted as used. The rest of the object is offered (safer than missing context) and is not charged to task cost. If the answer names a file and line range, the agent then reads that slice (follow-up).
- **grep/git:** the agent reads each command's stdout top to bottom. A re-scan is a second command or a second pass to finish an incomplete answer. Follow-up file slices are counted too.
- **Task cost** = tokens the modeled agent consumed: rco used fields + follow-up slices; grep/git full stdout + re-scans + follow-up slices.
- **Density** = (tokens of tool-output fields or lines actually used) / (task cost). A second figure, used / printed, shows how much of the tool dump was needed.
- **Correctness** is checked against ground truth (AST / file lines, `git merge-tree`, the mutant test file `tests/core/test_maplookup.py` for 587cb33).

### What `rco baseline --grep` does not do

`rco baseline --grep` cannot measure this. It is a per-commit estimate on the files each commit changed: rco counts the outlined parts (`map --for` those files against the parent); `--grep` counts `ctags -x` plus a grep for those tag names in the same files. Same commits, same skip rules, tokenizer **o200k_base**, JSON shape `commits[]` plus a summary. Its own assumptions say it is "an estimate from the files each commit changed, not a measurement of an agent", and it covers only those files; no import neighbors, no callers, no field-selective JSON read, no follow-up line reads, no multi-step tasks, no density, no correctness of a task answer. On this sha, last 10 code commits: rco total 28,900 tokens (median 1,665.5), grep+ctags total 86,764 (median 4,623). That is a useful outline-vs-ctags figure for history, not tokens to finish the tasks below.

Limits of the task model itself: field selection is assumed, not observed in a real agent; which keys are "needed" is a judgement recorded per task; grep follow-up for a definition without `line_end` reads through the next top-level def; no live edit or pytest run is included in the token count.

## Task results

| task | side | steps | re-scans | printed | used | follow-up | task cost | density (used/cost) | used/printed | correct? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| T1 find and open build_map to change its signature | rco | 2 | 0 | 81 | 61 | 383 | **444** | 0.14 | 0.75 | yes |
| T1 find and open build_map to change its signature | grep | 2 | 0 | 64 | 32 | 383 | **447** | 0.07 | 0.50 | yes |
| T2 which tests to run for 587cb33 | rco | 1 | 0 | 2,781 | 2,781 | 0 | **2,781** | 1.00 | 1.00 | yes |
| T2 which tests to run for 587cb33 | grep | 2 | 0 | 14 | 14 | 0 | **14** | 1.00 | 1.00 | yes |
| T3 can PR #193 merge onto release c58e371 | rco | 1 | 0 | 460 | 16 | 0 | **16** | 1.00 | 0.03 | yes |
| T3 can PR #193 merge onto release c58e371 | git | 1 | 0 | 25 | 4 | 0 | **25** | 0.16 | 0.16 | yes |
| T3 can PR #143 merge onto release c58e371 | rco | 1 | 0 | 336 | 56 | 0 | **56** | 1.00 | 0.17 | yes |
| T3 can PR #143 merge onto release c58e371 | git | 1 | 0 | 72 | 45 | 0 | **72** | 0.62 | 0.62 | yes |
| T4 contract changes of 587cb33 | rco | 1 | 0 | 2,866 | 509 | 0 | **509** | 1.00 | 0.18 | yes |
| T4 contract changes of 587cb33 | grep (partial) | 1 | 0 | 122 | 122 | 0 | **122** | 1.00 | 1.00 | **no** |
| T4 contract changes of 587cb33 | grep (completed) | 2 | 1 | 122 | 839 | 839 | **961** | 0.87 | n/a | yes |
| T5 merge order of open PRs #143 and #193 onto release | rco | 1 | 0 | 4,448 | 142 | 0 | **142** | 1.00 | 0.03 | yes |
| T5 merge order of open PRs #143 and #193 onto release | git | 3 | 0 | 182 | 182 | 0 | **182** | 1.00 | 1.00 | yes |

### T1: find where `build_map` is defined and open it to change its signature

The truth: `src/rco/core/build.py`, lines 116 to 143, sig `(repo: Path, sha: str, only: Sequence[str] | None=None) -> Map`.
Both sides are correct. Task cost is almost a tie (**444** rco vs **447** grep) because the follow-up function body (383 tokens) dominates. rco's used fields (path, line range, sig) are 61 tokens of 81 printed. grep prints 64 tokens (two hits, one in `docs/design/tree-contract.md`), of which 32 are the src hit, and its follow-up runs to the next top-level def (lines 116 to 145), one blank line past the function. rco needs no re-scan.

### T2: which tests to run for 587cb33

The truth: a mutant of that commit fails in `tests/core/test_maplookup.py`. Both lists include it. **rco `tests --list` costs 2,781 tokens** (172 node ids in 47 files; the JSON `tests` list also has `tests/test_cloud_guide.py` with no node id, 48 files). **grep costs 14 tokens** (2 files). Grep is much cheaper and still includes the failing file. rco is a safer superset, not a precise set. Builder's #191 claim of 313 to 172 test ids is confirmed (was 313 at 30d1562). File count did not drop.

### T3: can PR A merge onto release

Open PRs onto release/0.1.9 at this tip: #143 and #193 (#141 is closed, #159 is merged). #193 is clean (`git merge-tree` exit 0); #143 conflicts on 6 files, the same list rco reports. rco task cost is **16** (#193) and **56** (#143) by reading only `onto.clean` and `onto.conflicts`. git merge-tree task cost is **25** and **72** (tree sha + paths + exit, read in full). rco's printed dump is larger (460 and 336) because of the unused `uses` section; density of the rco dump is low (used/printed 0.03 and 0.17), which is the "offers more, charges less" case.

### T4: contract changes between 587cb33^ and 587cb33

The truth: 6 src contract rows, including added fields `Query.op` and `Query.arg`, plus `Query`, `query`, `answer`, and `__all__`, with callers. **rco is correct at 509 tokens** (the 6 src rows; 32 test-file rows in the same dump are not used; no file follow-up, because before/after and sigs are in the JSON). The grep def/class scan is **122 tokens and wrong**: it misses the two fields. To complete it takes a re-scan of the two src diffs (**839** more tokens, task cost **961**). rco is the cheaper complete answer.

### T5: merge order of the open PRs

rco `--order` reports `[[#193],[#143]]` with no cycle, and the pair conflicts match git (same 6 files as #143 vs release). Task cost **142** tokens (order + pair clean/conflicts) out of 4,448 printed. git's three `merge-tree` calls (each PR onto release, then the pair) cost **182** tokens and give the same verdict. rco is slightly cheaper if the agent field-selects; the unused part of the rco dump is large.

## Cards 1411 to 1414 and the #189 to #192 claims

- **1411 / #192 version bump: satisfied.** `rco --version` is 0.1.9; `baseline`'s `rco_version` is 0.1.9; `init` writes `repo-context-optimizer==0.1.9` and a workflow comment `rco 0.1.9`.
- **1412 / #189 merge-check names and one clean verdict: satisfied.** Schemas are `rco.merge-check/2`, `rco.merge-check.onto/1`, `rco.merge-check.uses/1`, `rco.merge-check.order/1`. The `uses` section has `uses_changes`, `overlap`, `impacted` and no `clean` field, so the same branch is no longer reported clean in one part and not in another. Onto verdicts still match `git merge-tree` (1407 remains fixed; #148 onto 3665ac3 is still clean).
- **1413 / #190 map reads the preloaded store: satisfied on a clean worktree, with a caveat on the times.** After `map --preload`, plain `rco map` reports `built.source: "store"`. 3 runs of `rco map --search build_map` with a fresh facts DB, egg-info moved aside: median **1.658 s** with no store, **0.749 s** after preload (vals 1.803/1.602/1.658 and 0.749/0.734/0.857). The claimed 2.0 s to 0.45 s is the same direction, not the same numbers on the test machine. If the worktree has the untracked `src/repo_context_optimizer.egg-info` from `pip install -e`, `built.source` is `"worktree"` and the same 3-run search is a median **1.773 s** both before and after preload; no speedup.
- **1414 / #191 tests precision: partly satisfied.** `--list` is 172 node ids (was 313), as claimed. The report still lists 48 test files (47 with node ids, plus `tests/test_cloud_guide.py` with none). Grep still names 2 files. Precision of the *id list* improved; the *file set* did not shrink.
- **Prose `map --search`:** still empty for "concept classifier", "prose queue", "extractor version" (grep 7 / 11 / 9 lines). Builder says this is by design (names and modules only). Those rows stay in the appendix, labeled out of scope, not as bugs. "adapter pattern" is also empty in rco; grep now has 4 lines, all in the vs-grep docs and the token chart from the previous report.

## What changed versus 30d1562

- #189, #190, #191, #192 are in this tip. Cards 1411 to 1413 are satisfied; 1414 is only partly so.
- `tests --list` dropped from 5,044 tokens / 313 ids to 2,781 tokens / 172 ids.
- `--preload` now speeds up a later `map` on a clean tree (it did not at 30d1562).
- Version and `init` pin say 0.1.9, not 0.1.8.
- merge-check schema names are current, and the double `clean` verdict is gone.
- Current open PRs onto release are #143 (`9267d60`) and #193 (`bda3f7a`). #159 has merged; #141 is closed.
- This report's headline is task cost. The earlier reports headed with per-command output size.

The harness, raw outputs and ground-truth files are kept outside the repo; the exact sequence of each row is in the tables.

## Appendix: output size, not task cost

Per-command stdout tokens and wall time, same method as the 30d1562 run (cold = fresh `RCO_FACTS_DB`, warm = same again, grep = first run). These figures are **not** tokens to finish a task. An agent that field-selects rco JSON does not consume the printed column; an agent that reads grep top to bottom does.

![Output size per command, not task cost: tokens printed, rco vs grep, log scale](../img/rco-vs-grep-tokens.svg)

## Table

The chart script reads this appendix table only (printed tokens, not task cost).

| row (new name; old) | task | rco cold / warm | rco tok | grep/git sequence | grep time | grep tok | answered? rco / grep | winner on output size |
|---|---|---|---:|---|---|---:|---|---|
| `map --for` | context to edit measure/baseline.py | 2.26 / 0.88 s | 19,854 | grep imports + defs of its 9 in-repo imports | 0.005 s | 3,346 | yes 9/9 / yes 8/9 (`rco/__init__.py` has no defs) | **grep** (5.9× fewer tok) |
| `map --list PATH` | nodes in core/maplookup.py | 1.66 / 0.79 s | 2,308 | grep def/class | 0.003 s | 242 | 13/17 (skips `_at`, `_matches`, `_module`, nested `go`) / 17/17 | **grep** |
| `map --list KIND` | every class | 1.71 / 0.77 s | 29,433 | git grep class | 0.011 s | 2,228 | 131 (AST: 152 py classes) / 163 lines | **grep** (13×) |
| `map --search tree_hash` | find a name | 1.73 / 0.85 s | 402 | git grep -F | 0.007 s | 12,556 | 8 nodes, all defs / yes, 127 lines | **rco** (31×) |
| `map --search module_hash` | find a name | 1.95 / 0.92 s | 242 | git grep -F | 0.007 s | 10,396 | yes / yes | **rco** (43×) |
| `map --search build_map` | find a name | 1.85 / 0.83 s | 244 | git grep -F | 0.007 s | 2,739 | yes / yes | **rco** (11×) |
| `map --search StoreConflict` | find a name | 2.22 / 0.86 s | 60 | git grep -F | 0.007 s | 921 | yes / yes | **rco** (15×) |
| `map --search line_begin` | find a name (a field in core/model.py) | 1.89 / 0.79 s | 50 | git grep -F | 0.006 s | 6,194 | yes (1 field) / yes, 42 lines | **rco** (124×) |
| `map --search "adapter pattern"` | out of scope (prose; names and modules only) | 1.60 / 0.83 s | 1 | git grep -F | 0.006 s | 291 | rco empty / 4 lines (vs-grep docs) | out of scope; grep finds docs |
| `map --search "concept classifier"` | out of scope (prose; names and modules only) | 1.68 / 0.81 s | 1 | git grep -F | 0.006 s | 484 | rco empty / 7 lines | out of scope; grep finds docs |
| `map --search "prose queue"` | out of scope (prose; names and modules only) | 2.33 / 0.88 s | 1 | git grep -F | 0.008 s | 942 | rco empty / 11 lines | out of scope; grep finds docs |
| `map --search "extractor version"` | out of scope (prose; names and modules only) | 1.94 / 0.86 s | 1 | git grep -F | 0.008 s | 565 | rco empty / 9 lines | out of scope; grep finds docs |
| `map --search "rco map"` | docs / name query | 1.74 / 0.80 s | 560 | git grep -F | 0.007 s | 12,827 | 2 nodes / 250 lines (docs) | rco on tok; grep answers the docs question |
| `map --get build_map` | where + sig | 1.85 / 0.81 s | 81 | git grep def build_map | 0.039 s | 64 | yes: path, lines 116 to 143, sig / yes (+1 docs hit) | ~tie (81 vs 64 tok) |
| `map --preload (old update)` | fill store | 2.83 / 0.22 s | 1,529 | ctags -R | 0.046 s | 3 | publishes .rco/rco.db / tags built | see 1413; output size is not the speedup |
| `map --clear` | empty store | 0.38 / 3.05 s | 19 | n/a | n/a | n/a | yes `cleared:true` | rco-only |
| `tree --for` | outline core/ | 0.27 / 0.19 s | 18,443 | grep def/class core/*.py | 0.004 s | 6,747 | 199/288 (public only, by design) / 288/288 | **grep** (2.7×) |
| `tree` | whole repo | 0.76 / 0.29 s | 172,533 | ctags -x | 0.037 s | 103,157 | 1,785/2,627 / 2,365 | **grep** (1.7×) |
| `forest` | core deps/users | 1.21 / 0.38 s | 11,098 | 2 git grep counts | 0.205 s | 466 | same sets / same | **grep** (24×) |
| `diff BASE HEAD` | contract changes 587cb33 | 1.22 / 0.26 s | 2,866 | `git diff -U0 \| grep def` | 0.004 s | 122 | all incl. `Query.op/arg` + callers / misses fields | rco answers; grep 23× cheaper to print |
| `diff --staged` | same, staged | 1.13 / 0.30 s | 2,867 | git diff --cached ... | 0.005 s | 122 | same | same |
| `diff --worktree` | same, unstaged+untracked | 1.28 / 0.27 s | 2,870 | git diff + ls-files | 0.031 s | 592 | same | same |
| `tests BASE HEAD (old affected)` | tests for 587cb33 | 2.70 / 1.56 s | 3,831 | diff --name-only + rg importers | 0.027 s | 37 | both include test_maplookup.py; **rco: 48 files / 172 test ids** (was 313), grep 2 files | **grep** on output size; see T2 |
| `tests --list` | node ids | 2.38 / 1.55 s | 2,781 | rg step | 0.021 s | 14 | same | **grep** (199×) |
| `tests --staged` | staged | 2.43 / 2.61 s | 2,781 | --cached | 0.021 s | 7 | yes / yes | **grep** |
| `tests --worktree` | unstaged+untracked | 2.81 / 1.78 s | 2,781 | worktree | 0.033 s | 7 | yes / yes | **grep** |
| `tests --ignore GLOB` | CHANGELOG-only 6693893 | 0.85 / 0.49 s | 1 | grep -v | 0.004 s | 0 | both nothing | tie |
| `tests (no --ignore)` | same commit | 1.17 / 0.55 s | 16 | git grep -l CHANGELOG tests | 0.016 s | 18 | 1 test id / 1 file | tie |
| `verify --schema (old live)` | dump vs code, 3 drifts | 0.31 / 0.18 s | 121 | diff | 0.005 s | 282 | **3/3** / noise | **rco** |
| `verify --openapi` | 2 route drifts | 0.18 / 0.29 s | 104 | grep JSON + routes | 0.005 s | 52 | **2/2** / by eye | rco answers; grep cheaper to print |
| `verify --help-text` | `rco map --help` vs code | 0.90 / 0.43 s | 49 | grep flags both sides | 0.139 s | 143 | **correct: 0 findings** / correct | **rco** (3× fewer tok) |
| `merge-check BR --onto (old triage)` | #148@5ed36d8 onto 3665ac3 | 4.39 / 0.82 s | 239 | git merge-tree | 0.005 s | 4 | **clean: true** = git / exit 0 | git (60×), same answer |
| `merge-check BR... --base --head (old notice)` | #141/#154/#157 use #148's changes? | 3.73 / 0.97 s | 508 | git diff \| grep -w | 0.021 s | 211 | none use them / none | **grep** (2.4×), same answer |
| `merge-check --order (old plan)` | order #141 #148 #154 #157 onto 3665ac3 | 7.20 / 1.71 s | 4,851 | pairwise merge-tree | 0.025 s | 120 | **[[148,154,157],[141]]**, no cycle / same 4 files | git (40×), same answer |
| `merge-check --onto (current)` | #143 #193 onto c58e371 | 3.45 / 0.98 s | 667 | merge-tree per PR | 0.014 s | 57 | #143 not clean (6 files), #193 clean, same as git / same | git (12×), same answer |
| `merge-check --order (current)` | same 2 | 4.96 / 0.99 s | 4,448 | merge-tree per PR + pair | 0.012 s | 57 | [[193],[143]], pair conflicts match git / same | git (78×), same answer |
| `baseline --last 10 (old replay)` | rco savings | 4.68 / 1.94 s | 566 | git show \| wc -c | 0.070 s | 3 | yes (estimate, o200k_base, 28,900 total) / no-rco side only | rco-only job |
| `baseline --since 2026-11-29` | 90 commits | 29.02 / 16.20 s | 3,356 | same loop | 1.188 s | 4 | yes (500,184 total) / no-rco side only | rco-only job |
| `baseline --grep` | grep+ctags estimate, last 10 | 0.87 / 0.76 s | 558 | n/a | n/a | n/a | yes (o200k_base, 86,764 total); not task cost | n/a |
| `baseline --pr 148 (PR_BASE/PR_HEAD set)` | #148 | 2.49 / 0.96 s | 306 | git show \| wc -c | 0.018 s | 3 | yes / no-rco side only | rco-only job |
| `init` | set up a repo | n/a | n/a | n/a | n/a | n/a | writes rco.toml + workflow using current names, pins 0.1.9, hook uses `rco map --preload` | n/a |
