# rco vs grep, git and ctags at `30d1562390e3`: appendix, output size per command, not task cost

**This page measures what one command prints, not what a task costs.** An agent reads rco's JSON object only for the fields it needs, while it reads grep output top to bottom and often searches again, so a smaller output here does not mean a cheaper task. The README's proof is tokens to finish a task; this page is kept for its right-or-wrong checks and timings. Since this run, #189, #190 and #191 changed `merge-check`, `map --preload` and `rco tests`; their rows are not remeasured here.

![Output size per command, not task cost: tokens printed, rco vs grep, log scale](../img/rco-vs-grep-tokens.svg)

Grep or git was faster on every row (0.002 to 1.1 s, against rco's 0.2 to 26 s cold and 0.2 to 15 s warm) and printed fewer tokens on most. rco printed less on finding a name (`map --search`), and was the only sequence right on contract changes grep misses (`diff`) and on drift in a schema dump (`verify --schema`); `baseline` is a job grep has no sequence for.

Every command, flag and folded-in job of release/0.1.9, run on rco's own tree after bug cards 1406 to 1409 landed. The earlier run at `3665ac360ffc`, before those fixes, is kept in [rel019-vs-grep.md](rel019-vs-grep.md).

rco installed with `pip install -e` into a fresh venv from a fresh clone of release/0.1.9 at **`30d1562390e345e44c5a9f489f00af4cb0b625cc`** (merge of #188). `rco --help` lists exactly the 9 commands: tree, diff, tests, init, verify, map, baseline, merge-check, forest. `rco update`, `live` and `affected` are refused with "gone; use `rco map --preload` / `rco verify` / `rco tests`". **Still on old names at this sha:** `rco --version` and `baseline`'s `rco_version` say 0.1.8; `init` pins `repo-context-optimizer==0.1.8`; `merge-check` JSON keeps the `rco.notice/2`, `rco.triage/1` and `rco.plan/1` schema names.

Method is the same as the `3665ac360ffc` run: the same rows and commands, renamed. Tokens = tiktoken **cl100k_base** of stdout. rco **cold** = fresh `RCO_FACTS_DB`, **warm** = same again. grep time = first run. The answered column is checked against ground truth (AST of the files, `git merge-tree`, the mutant test file from the old run). For comparability, the merge-check rows use the same pinned old PR heads (#141 `90bca3b`, #148 `5ed36d8`, #154 `fef8753`, #157 `ada4953`) onto the old release `3665ac3`. Two rows were added on the open PRs at run time (#141 `90bca3b`, #143 `9267d60`, #159 `29fdc41`) onto `30d1562`. The harness, raw outputs and ground-truth files are kept outside the repo; the exact sequence of each row is in the table.

Timing note: the machine ran slower than at the 3665ac3 run (the same unchanged `diff` row went from 0.92 to 1.42 s cold), so compare seconds within this report, not across reports.

## Table

| row (new name; old) | task | rco cold / warm | rco tok | grep/git sequence | grep time | grep tok | answered? rco / grep | winner |
|---|---|---|---:|---|---|---:|---|---|
| `map --for` | context to edit measure/baseline.py | 2.73 / 0.94 s | 19,696 | grep imports + defs of its 9 in-repo imports | 0.006 s | 3,346 | yes 9/9 / yes 8/9 (`rco/__init__.py` has no defs) | **grep** (5.9× fewer tok) |
| `map --list PATH` | nodes in core/maplookup.py | 2.01 / 0.91 s | 2,308 | grep def/class | 0.003 s | 242 | 13/17 (skips `_at`,`_matches`,`_module`,nested `go`) / 17/17 | **grep** |
| `map --list KIND` | every class | 1.95 / 0.91 s | 29,336 | git grep class | 0.012 s | 2,228 | 131 (AST: 152 py classes) / 163 lines (some false hits) | **grep** (13×) |
| `map --search tree_hash` | find a name | 1.91 / 0.86 s | 402 | git grep -F | 0.007 s | 12,359 | 8 nodes, all defs / yes, 124 lines | **rco** (31×) |
| `map --search module_hash` | " | 2.01 / 0.92 s | 242 | " | 0.007 s | 10,198 | yes / yes | **rco** (42×) |
| `map --search build_map` | " | 1.85 / 0.86 s | 244 | " | 0.007 s | 2,181 | yes / yes | **rco** (8.9×) |
| `map --search StoreConflict` | " | 1.91 / 0.90 s | 60 | " | 0.035 s | 716 | yes / yes | **rco** (12×) |
| `map --search line_begin` | " (now a field in core/model.py) | 1.93 / 0.88 s | 50 | " | 0.006 s | 5,944 | yes (1 field) / yes, 38 lines | **rco** (119×) |
| `map --search "adapter pattern"` | " | 1.86 / 0.83 s | 1 | " | 0.007 s | 0 | both empty (true) | tie |
| `map --search "concept classifier"` | prose query | 1.83 / 0.85 s | 1 | " | 0.008 s | 85 | **rco empty** / 3 lines | **grep** |
| `map --search "prose queue"` | prose query | 1.89 / 0.84 s | 1 | " | 0.006 s | 511 | **rco empty** / 6 lines | **grep** |
| `map --search "extractor version"` | prose query | 1.89 / 0.95 s | 1 | " | 0.009 s | 136 | **rco empty** / 4 lines | **grep** |
| `map --search "rco map"` | docs query | 1.90 / 0.87 s | 560 | " | 0.007 s | 8,608 | 2 nodes / 188 lines (docs) | rco on tok; grep answers the docs question |
| `map --get build_map` | where + sig | 1.98 / 1.03 s | 81 | git grep def build_map | 0.037 s | 64 | **yes: path, line 116 to 143, sig** (1409 fixed) / yes (+1 docs hit) | ~tie (81 vs 64 tok); rco exact |
| `map --preload (old update)` | fill store | 2.50 / 0.19 s | 1,521 | ctags -R | 0.068 s | 3 | publishes .rco/rco.db / tags built | see store note |
| `map --clear` | empty store | 0.37 / 2.50 s | 19 | n/a | n/a | n/a | yes `cleared:true` | rco-only |
| `tree --for` | outline core/ | 0.31 / 0.21 s | 18,297 | grep def/class core/*.py | 0.004 s | 6,670 | 197/285 (public only, by design) / 285/285 | **grep** (2.7×) |
| `tree` | whole repo | 0.74 / 0.33 s | 171,383 | ctags -x | 0.034 s | 102,457 | 1,771/2,604 / 2,347 | **grep** (1.7×) |
| `forest` | core deps/users | 1.27 / 0.34 s | 11,023 | 2 git grep counts | 0.186 s | 466 | same sets / same | **grep** (24×) |
| `diff BASE HEAD` | contract changes 587cb33 | 1.42 / 0.31 s | 2,866 | `git diff -U0 \| grep def` | 0.005 s | 122 | all incl. `Query.op/arg` + callers / misses fields | rco answers; grep 23× cheaper |
| `diff --staged` | same, staged | 1.21 / 0.27 s | 2,867 | git diff --cached ... | 0.005 s | 122 | same | same |
| `diff --worktree` | same, unstaged+untracked | 1.53 / 0.28 s | 2,870 | git diff + ls-files | 0.030 s | 592 | same | same |
| `tests BASE HEAD (old affected)` | tests for 587cb33 | 2.52 / 2.01 s | 6,094 | diff --name-only + rg importers | 0.032 s | 37 | both include test_maplookup.py (the mutant-failing file); **rco: 48 files / 313 test ids**, grep 2 files | **grep** (precision); rco safe superset, now bigger than before (45to48 files) |
| `tests --list` | paths only | 2.47 / 1.70 s | 5,044 | rg step | 0.022 s | 14 | same (rco now prints test node ids) | **grep** (360×) |
| `tests --staged` | staged | 2.50 / 1.69 s | 5,044 | --cached | 0.023 s | 7 | yes / yes | **grep** |
| `tests --worktree` | unstaged+untracked | 2.76 / 1.77 s | 5,044 | worktree | 0.032 s | 7 | yes / yes | **grep** |
| `tests --ignore GLOB` | CHANGELOG-only 6693893 | 1.09 / 0.45 s | 1 | grep -v | 0.004 s | 0 | both nothing | tie |
| `tests (no --ignore)` | same commit | 1.11 / 0.72 s | 16 | git grep -l CHANGELOG tests | 0.008 s | 18 | 1 test id / 1 file | tie |
| `verify --schema (old live)` | dump vs code, 3 drifts | 0.21 / 0.18 s | 121 | diff | 0.009 s | 282 | **3/3** / noise | **rco** |
| `verify --openapi` | 2 route drifts | 0.20 / 0.18 s | 104 | grep JSON + routes | 0.005 s | 52 | **2/2** / by eye | rco answers; grep cheaper |
| `verify --help-text` | `rco map --help` vs code | 0.87 / 0.46 s | 47 | grep flags both sides | 0.202 s | 143 | **correct: 0 findings** (1408 fixed) / correct | **rco** (3× fewer tok) |
| `merge-check BR --onto (old triage)` | #148@5ed36d8 onto 3665ac3 | 3.51 / 0.80 s | 231 | git merge-tree | 0.010 s | 4 | **clean: true** = git (1407 fixed); 231 tok (was 43,100) / exit 0 | git (58×), same answer |
| `merge-check BR... --base --head (old notice)` | #141/#154/#157 use #148's changes? | 3.76 / 1.01 s | 500 | `git diff \| grep -w` | 0.023 s | 211 | none use them / none | **grep** (2.4×), same answer |
| `merge-check --order (old plan)` | order #141 #148 #154 #157 onto 3665ac3 | 8.38 / 1.92 s | 4,849 | pairwise merge-tree | 0.028 s | 120 | **[[148,154,157],[141]]**, no cycle; 141's 4 conflict files (1406 fixed) / same 4 files | git (40×), same answer |
| `merge-check BR... --onto (current)` | #141 #143 #159 onto 30d1562 | 5.13 / 1.65 s | 708 | merge-tree per PR | 0.026 s | 101 | all 3 not clean, same conflict files as git / same | git (7×), same answer |
| `merge-check --order (current)` | same 3 | 4.38 / 1.36 s | 2,084 | merge-tree per PR | 0.019 s | 101 | one layer [[141,143,159]], no cycle; pair conflicts 141×159, 143×159 match git (all 3 also conflict with onto) / same | git (21×), same answer |
| `baseline --last 10 (old replay)` | rco savings | 4.77 / 2.33 s | 580 | `git show \| wc -c` | 0.059 s | 3 | yes (estimate) / no-rco side only | rco-only |
| `baseline --since 2026-11-29` | 82 commits | 26.23 / 14.78 s | 3,077 | same loop | 1.090 s | 4 | yes / no-rco side only | rco-only |
| `baseline --grep` | grep+ctags estimate | 0.80 / 0.72 s | 574 | n/a | n/a | n/a | yes | n/a |
| `baseline --pr 148 (PR_BASE/PR_HEAD set)` | #148 | 2.63 / 0.79 s | 306 | `git show \| wc -c` | 0.018 s | 3 | yes / no-rco side only | rco-only |
| `init` | set up a repo | n/a | n/a | n/a | n/a | n/a | writes rco.toml + workflow using **`rco diff`, `rco tests`, `rco merge-check`, `rco map --preload`**; `--hooks` writes `rco map --preload --name $branch`. No old names | n/a |

## Store (map --preload / lazy fill)
5 alternating runs of `rco map --search build_map`, each with a fresh facts DB: with no `.rco` store, median **2.45 s**; right after `rco map --preload`, median **2.69 s**. `map` still gets no speedup from a preloaded store. The speedup is still only its own facts cache (cold to warm, about 1.9 to 0.9 s in the table).

## Bugs 1406 to 1409 (all merged on this head: #162, #163, #164, #166)
- **1406 `merge-check --order`: fixed.** It no longer reports a false cycle. Order `[[148,154,157],[141]]` and #141's 4 conflict files match `git merge-tree`. On the current PRs, its pair conflicts (141×159, 143×159, 141×143 clean) match git.
- **1407 `merge-check --onto`: fixed.** #148 is `clean: true`, as git says (exit 0); output fell from 43,100 to 231 tokens. On the current PRs, all three are not clean with the same files as git. Leftover: the `notice` section's `clean: true` sits next to `onto.clean: false` for the same branch, which is easy to misread.
- **1408 `verify --help-text`: fixed.** It reports 0 findings for `rco map --help`, and that is correct (all 10 flags exist in commands/map.py + common.py).
- **1409 `map --get`: fixed.** It returns `path` `src/rco/core/build.py`, `line_begin` 116 and `line_end` 143, and the line matches grep.

## Prose search gap (rechecked)
Unchanged. "concept classifier", "prose queue" and "extractor version" each give **0 rco nodes**, while grep finds **3 / 6 / 4** lines. `--search` matches node names only, so concept or prose queries still need grep.

## Where rco wins
- `map --search` for identifiers: 9 to 119× fewer tokens, with the same definitions.
- `verify --schema`: the only readable answer; `diff` is noise. `verify --help-text` is now correct and 3× smaller.
- `diff`: the only sequence that catches field changes (`Query.op/arg`) and names callers.
- `map --get`: now exact (path + line range), close to grep on tokens.
- `baseline`: rco-only job.

## Where grep/git wins or ties
- Wall time: grep/git takes 0.002 to 1.1 s; rco takes 0.2 to 26 s cold and 0.2 to 15 s warm.
- Tokens: grep is smaller on `map --for` (5.9×), `map --list` (9 to 13×), `tree --for`, `tree`, `forest` (24×), all `tests` rows (up to 720×) and all `merge-check` rows (2.4 to 58×), with the same answers on merge-check now.
- `tests` grew: 48 files / 313 ids (old run: 45 files) where 1 file actually fails; it is still a safe superset, not a precise selection.
- Prose queries: rco is still empty.

## Wrong answers
None of rco's old wrong answers remain (1406 to 1409 fixed). Still partial by design: `map --list PATH` skips private and nested defs (13/17), `tree` outlines public defs only, and prose search returns nothing.
