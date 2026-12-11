# rco 0.2.3 remeasure: every language and command at `3ff9844`

Measured on 2026-12-05 (America/Los_Angeles). The tip is `3ff9844` of release/0.2.3 (pull request #311 into main), with the doc-to-contract links (`--docs`, `--doc-text`, `--stale-docs`, `--doc-refs`) and the `rco tests` cold-start fix landed. The older side is `f48a51e`, the tip of release/0.2.2 that [the 0.2.2 remeasure](rel-022-measure.md) measured. The 0.2.2 tip still printed `rco 0.2.1`, so every figure here names a sha, never a version. Only measured numbers are in this file. A cell with no number says `not measured` and why. The tables below are the record.

Machine: 8 CPUs, shared with other jobs (load average about 4 to 5 before the timing runs began), Python 3.13. Speed differences under about 10 percent, or under 0.2 s, are noise.

## What was measured, and how

Every measurement of the 0.2.2 remeasure was run again at `3ff9844`, with the same scripts, the same pinned repositories at the same HEADs and the same method. Cells were compared one by one against the 0.2.2 run. Where a cell did not change, the table says so by showing both values.

- **Map savings** (replay): the last 10 code commits of each pinned repository at its checked-out HEAD. Without rco: the changed files, the in-repo files they import (one hop) and the importers of any file whose public signature changed. With rco: the `rco map --for CHANGED` JSON (no token budget) plus the changed files. A commit where rco sends no map is a tie. Tokens: tiktoken `o200k_base`. W/T/L is win, tie, loss. The same script ran on both shas.
- **Test selection**: `tools/select_truth.py` fixtures, 18 languages. Each mutation is committed alone and `rco tests` is scored against the `failed` list in the fixture's `truth.json` (the test files whose command failed with that one change). A miss is a failed test file the selection left out; a run-all answer counts as selecting the suite. The `failed` lists are the committed ones. They were not re-measured here, because that needs each language's toolchain.
- **Grid cells**: three sources, named in each row. `sample` is the polyglot sample repo (one class, function and test per language, two commits, sha `b37d1929`; the 0.2.2 run used the same files as `262451de`) run with `rco` at `3ff9844`. `fixture` is `tests/fixtures/contracts/LANG` at `3ff9844`. `real` is files of a pinned repository at its HEAD. `rco tree`, `map --for`, `forest` edges, `diff --worktree`, `tests --worktree --list`, `merge-check` and `baseline --last 1` were run on each.
- **Doc links** (new in 0.2.3, off by default): `rco map --docs`, `rco map --doc-refs` and `rco diff --stale-docs` on every pinned repository at HEAD and on the replay commits; `--doc-text` was run on two repositories (vite and okhttp). See the section below.
- **Speed**: wall time of one command, cold (no facts database, no `.rco`) and `warm_same` (one untimed run first on the same database), each command with its own `RCO_FACTS_DB`. Both shas alternate per repetition. `BASE` is HEAD~3 (HEAD~1 in the sample). Repetitions per cell: 3 for the sample, ripgrep, cli, nvm and serilog; 2 for Newtonsoft.Json, okhttp, Alamofire, vite and rubocop; 1 for redis, django, guava and laravel-framework.

## Map savings: last 10 commits, 0.2.2 (`f48a51e`) and 0.2.3 (`3ff9844`)

| language | repo `HEAD` | total saved 0.2.2 | total saved 0.2.3 | median 0.2.2 | median 0.2.3 | W/T/L 0.2.2 | W/T/L 0.2.3 | with-rco tokens 0.2.2 | with-rco tokens 0.2.3 |
|---|---|---|---|---|---|---|---|---|---|
| Python | django `c896b3e53` | 3.3% | 3.3% | -0.1% | -0.1% | 4/0/6 | 4/0/6 | 736,264 | 736,264 |
| Python | transformers `e5bbd1d6f` | 36.4% | 36.4% | 28.5% | 28.5% | 10/0/0 | 10/0/0 | 2,171,386 | 2,171,386 |
| JS/TS | vite `7d0c054f4` | 60.8% | 60.8% | 61.9% | 61.9% | 7/3/0 | 7/3/0 | 385,966 | 385,966 |
| Go | cli `aec380891` | 70.2% | 70.2% | 0.2% | 0.2% | 4/0/6 | 4/0/6 | 656,360 | 656,360 |
| Java | guava `cdb3863e0` | 58.5% | 58.5% | 65.3% | 65.3% | 8/0/2 | 8/0/2 | 660,861 | 660,861 |
| C# | Newtonsoft.Json `52fa3aef1` | 63.7% | 63.7% | 69.8% | 69.8% | 10/0/0 | 10/0/0 | 975,971 | 975,971 |
| C# | serilog `43105b350` | 36.2% | 36.2% | 38.0% | 38.0% | 7/0/3 | 7/0/3 | 193,395 | 193,395 |
| Kotlin (with Java) | okhttp `b7d98b0c8` | 28.3% | 28.3% | 31.9% | 31.9% | 7/0/3 | 7/0/3 | 600,927 | 600,927 |
| PHP | laravel-framework `1f4b7cde5` | 19.8% | 19.8% | 27.1% | 27.1% | 8/0/2 | 8/0/2 | 731,341 | 731,341 |
| Ruby | rubocop `66964fd16` | 23.1% | 23.1% | 9.3% | 9.3% | 7/0/3 | 7/0/3 | 217,843 | 217,843 |
| Rust | ripgrep `3e85c6c14` | 35.3% | 35.3% | 49.3% | 49.3% | 6/3/1 | 6/3/1 | 598,886 | 598,886 |
| Swift | Alamofire `d0c82bba2` | 37.0% | 37.0% | 40.5% | 40.5% | 9/0/1 | 9/0/1 | 531,864 | 531,864 |
| shell | nvm `eb0c8b95c` | 0.0% | 0.0% | 0.0% | 0.0% | 0/10/0 | 0/10/0 | 649,529 | 649,529 |
| C | redis `15d19442c` | 54.4% | 54.4% | -36.9% | -36.9% | 2/0/8 | 2/0/8 | 2,162,504 | 2,162,504 |

Both the without-rco and the with-rco token totals are the same on both shas for all 14 repositories (checked: every summary field is equal), so no savings figure moved. The 0.2.3 source changes are doc links (off unless a flag is given), the `rco tests` fix and CI files; the map JSON that the replay sends is unchanged. Languages with no pinned repository in the 0.2.3 set (SQL, PowerShell, CSS, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue/Svelte/Astro) were not replayed: see the unmeasured list.

## Test selection: fixtures, 0.2.2 (`f48a51e`) and 0.2.3 (`3ff9844`)

`direct` is the default (test functions that name a changed function, class or constant, and callers). `cautious` is `rco tests --cautious`. `selected` is the sum over mutations of test files selected, out of mutations times suite size.

| language | mutations | failing test files | hit 0.2.2 direct | miss 0.2.2 direct | selected 0.2.2 direct | hit 0.2.3 direct | miss 0.2.3 direct | selected 0.2.3 direct | selected 0.2.3 cautious | mutations with `file::name` ids (0.2.2 / 0.2.3) |
|---|---|---|---|---|---|---|---|---|---|---|
| c | 7 | 9 | 9 | 0 | 14/14 | 9 | 0 | 14/14 | 14/14 | 0 / 0 |
| cobol | 10 | 12 | 12 | 0 | 13/30 | 12 | 0 | 13/30 | 13/30 | 0 / 0 |
| csharp | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| docker | 3 | 3 | 3 | 0 | 3/9 | 3 | 0 | 3/9 | 4/9 | 3 / 3 |
| go | 4 | 6 | 6 | 0 | 8/16 | 6 | 0 | 8/16 | 8/16 | 4 / 4 |
| graphql | 1 | 1 | 1 | 0 | 1/2 | 1 | 0 | 1/2 | 1/2 | 0 / 0 |
| java | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| js | 4 | 7 | 7 | 0 | 8/16 | 7 | 0 | 8/16 | 8/16 | 3 / 3 |
| kotlin | 4 | 7 | 7 | 0 | 16/16 | 7 | 0 | 16/16 | 16/16 | 0 / 0 |
| php | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| proto | 4 | 4 | 4 | 0 | 7/20 | 4 | 0 | 7/20 | 7/20 | 0 / 0 |
| pyi | 1 | 1 | 1 | 0 | 2/3 | 1 | 0 | 2/3 | 2/3 | 0 / 0 |
| python | 6 | 9 | 9 | 0 | 9/24 | 9 | 0 | 9/24 | 9/24 | 6 / 6 |
| ruby | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| rust | 7 | 8 | 8 | 0 | 16/21 | 8 | 0 | 16/21 | 16/21 | 4 / 4 |
| sfc | 9 | 10 | 10 | 0 | 10/36 | 10 | 0 | 10/36 | 10/36 | 1 / 1 |
| swift | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| terraform | 9 | 13 | 13 | 0 | 34/45 | 13 | 0 | 34/45 | 34/45 | 0 / 0 |

Total: 89 mutations, 125 failing test files. Hits 0.2.2 direct 125, 0.2.3 direct 125. Misses 0.2.2 direct 0, 0.2.3 direct 0, 0.2.3 cautious 0. Mutations on which a selection ran the whole suite, direct and cautious together: 0. The selected counts, hits and `file::name` id counts are the same in both versions for 18 of 18 languages.

Test-function ids (`path::name`) are returned for Python, Go, JS/TS and Rust on these fixtures; the SFC fixture gets one through its `.ts` test (same as 0.2.2). Java has code for it (`java_nodes.py`) but no fixture mutation narrows, because no fixture test body names a changed method. Kotlin, C#, PHP, Ruby, Swift, C and the other languages return whole test files. The Java probe was run again on both shas (a three-line `Box.java` with `open` and `size`, a `BoxTest.java` with two `@Test` methods, one commit each): changing the body of `open` selected `BoxTest.java::testOpen` only, in `direct` and `cautious`, on `f48a51e` and `3ff9844`; changing the signature of `open` selected the whole `BoxTest.java` on both.

Not scored: shell, PowerShell and CSS have no test-file pattern (the sample returns `none`). SQL and GraphQL: a change selects every test when no code file names it (the sample returns `all`, 17 test files). These four have no fixture, so their hits and misses are not measured. Selection on real repositories (fmt, element-plus, skeleton, terraform-aws-vpc) was not re-run: the clones are not in the 0.2.3 set.

## Grid cells, per language and command

Sources are named in each cell group: `s` is the sample, `f` the fixture, `r` the real repository. Counts are nodes with the field over nodes, so `9/14` is 9 of 14 nodes.

### Map and tree nodes (`rco tree`, `rco map --for`)

| language | node kinds (fixture, `attrs.kind` in brackets) | `sig` s / f / r | `doc` s / f / r | `lines` s / f / r | module doc f |
|---|---|---|---|---|---|
| python | `class`, `command`, `constant`, `field`, `flag`, `function`, `method`, `route` (alias, enum, protocol, struct) | 9/14 / 14/22 / 378/405 | 4/14 / 9/22 / 201/405 | 10/14 / 18/22 / 405/405 | 5 |
| js | `class`, `command`, `constant`, `field`, `flag`, `function`, `method`, `route` (class, enum, interface, type) | 2/6 / 7/21 / 317/363 | 1/6 / 4/21 / 107/363 | 0/6 / 0/21 / 0/363 | 2 |
| go | `class`, `command`, `constant`, `field`, `flag`, `function`, `method` (alias, interface, struct) | 6/8 / 12/21 / 457/529 | 1/8 / 12/21 / 88/529 | 0/8 / 0/21 / 0/529 | 0 |
| java | `class`, `command`, `constant`, `field`, `flag`, `method`, `route` (class, enum, interface, record) | 4/7 / 8/27 / 56/59 | 1/7 / 8/27 / 59/59 | 0/7 / 0/27 / 0/59 | 0 |
| csharp | `class`, `constant`, `field`, `method` (class, enum, interface, record, struct) | 3/6 / 10/18 / 158/158 | 0/6 / 3/18 / 156/158 | 0/6 / 0/18 / 0/158 | 0 |
| kotlin | `class`, `command`, `constant`, `field`, `flag`, `function`, `method`, `route` (class, enum, interface, typealias) | 5/9 / 16/33 / 243/252 | 2/9 / 6/33 / 112/252 | 0/9 / 0/33 / 0/252 | 0 |
| php | `class`, `constant`, `field`, `function`, `method` (class, enum, interface, trait) | 5/9 / 8/15 / 630/691 | 2/9 / 4/15 / 685/691 | 0/9 / 0/15 / 0/691 | 0 |
| ruby | `class`, `constant`, `field`, `function`, `method` (class, module, struct) | 1/4 / 1/12 / 4/16 | 1/4 / 4/12 / 2/16 | 0/4 / 0/12 / 0/16 | 2 |
| rust | `class`, `command`, `constant`, `field`, `flag`, `function`, `method`, `route` (enum, struct, trait, type) | 5/7 / 17/29 / 926/1062 | 1/7 / 11/29 / 126/1062 | 0/7 / 0/29 / 0/1062 | 2 |
| swift | `class`, `constant`, `field`, `function`, `method` (enum, protocol, struct, typealias) | 3/5 / 7/14 / 224/265 | 2/5 / 4/14 / 207/265 | 0/5 / 0/14 / 0/265 | 3 |
| shell | `function` () | 1/1 / 1/1 / 189/203 | 1/1 / 1/1 / 68/203 | 0/1 / 0/1 / 0/203 | 1 |
| powershell | `function` () | 1/1 / 1/1 / not measured (no pinned repo) | 1/1 / 1/1 / not measured (no pinned repo) | 0/1 / 0/1 / not measured (no pinned repo) | 1 |
| css | `constant`, `field` () | 0/5 / 0/5 / not measured (no pinned repo) | 0/5 / 0/5 / not measured (no pinned repo) | 0/5 / 0/5 / not measured (no pinned repo) | 1 |
| sql | `column`, `index`, `procedure`, `table`, `view` () | 4/10 / 4/7 / not measured (no pinned repo) | 0/10 / 1/7 / not measured (no pinned repo) | 0/10 / 0/7 / not measured (no pinned repo) | 0 |
| docker | `class`, `constant`, `field`, `function` (copy, env, stage) | 4/5 / 3/4 / not measured (no pinned repo) | 0/5 / 0/4 / not measured (no pinned repo) | 0/5 / 0/4 / not measured (no pinned repo) | 0 |
| proto | `class`, `constant`, `field`, `method` (enum, import, message, service) | 4/11 / 3/10 / not measured (no pinned repo) | 0/11 / 0/10 / not measured (no pinned repo) | 0/11 / 0/10 / not measured (no pinned repo) | 0 |
| graphql | `class`, `field` (enum, input, interface, type, union) | 4/7 / 5/13 / not measured (no pinned repo) | 0/7 / 0/13 / not measured (no pinned repo) | 0/7 / 0/13 / not measured (no pinned repo) | 3 |
| pyi | `class`, `constant`, `field`, `function`, `method` (alias, enum, protocol, struct) | 5/7 / 9/12 / not measured (no pinned repo) | 0/7 / 0/12 / not measured (no pinned repo) | 7/7 / 12/12 / not measured (no pinned repo) | 1 |
| c | `class`, `constant`, `field`, `function` (enum, struct, typedef, union) | 4/7 / 8/15 / 3575/4939 | 0/7 / 3/15 / 1787/4939 | 0/7 / 0/15 / 0/4939 | 2 |
| terraform | `class`, `constant`, `export`, `field`, `function` (local, module, output, resource, run, variable) | 6/8 / 4/6 / not measured (no pinned repo) | 1/8 / 1/6 / not measured (no pinned repo) | 0/8 / 0/6 / not measured (no pinned repo) | 0 |
| cobol | `class`, `field`, `procedure` (program) | 0/7 / 1/4 / not measured (no pinned repo) | 1/7 / 1/4 / not measured (no pinned repo) | 0/7 / 0/4 / not measured (no pinned repo) | 1 |
| sfc | `class`, `constant`, `field` (component) | 6/12 / 1/3 / not measured (no pinned repo) | 2/12 / 0/3 / not measured (no pinned repo) | 0/12 / 0/3 / not measured (no pinned repo) | 1 |

Real repositories for the `r` cells (about 12 files each, at `3ff9844`): python django `c896b3e53`; js vite `7d0c054f4`; go cli `aec380891`; java guava `cdb3863e0`; csharp Newtonsoft.Json `52fa3aef1`; kotlin okhttp `b7d98b0c8`; php laravel-framework `1f4b7cde5`; ruby rubocop `66964fd16`; rust ripgrep `3e85c6c14`; swift Alamofire `d0c82bba2`; shell nvm `eb0c8b95c`; c redis `15d19442c`. PowerShell shares the shell fixture (`sh`) and has no pinned repository. Note the `sh` fixture holds one shell function, so the PowerShell kinds come from the sample only.

### Commands (sample at `b37d1929` run with rco `3ff9844`, plus fixture and real edge counts)

| language | `forest`: files with an outgoing edge (s / f / r) | `diff` callers on a signature change (s) | `rco tests` select, direct / cautious (s) | `merge-check` uses (s) | `baseline --last 1` tokens, rco side (s) | `map --for` tokens: file / parts / whole JSON (s) |
|---|---|---|---|---|---|---|
| python | 3/8 / 1/6 / 2131/2943 (django) | 1 callers | tests (1) / tests (1) | py/test_lib.py:add | 219 | 67 / 189 / 319 |
| js | 2/3 / 2/6 / 639/1652 (vite) | 2 callers | tests (1) / tests (1) | js/lib.test.ts:add | 195 | 59 / 165 / 295 |
| go | 2/5 / 1/7 / 844/1131 (cli) | no contract change in this probe | tests (2) / tests (2) | none | 95 | 49 / 149 / 279 |
| java | 3/3 / 2/8 / 3130/3258 (guava) | 2 callers | tests (2) / tests (2) | java/src/main/java/a/Use.java:open | 193 | 37 / 158 / 1141 |
| csharp | 2/3 / 2/4 / 740/951 (Newtonsoft.Json) | 2 callers | tests (1) / tests (1) | cs/Use.cs:Open | 172 | 37 / 141 / 271 |
| kotlin | 3/3 / 2/6 / 529/576 (okhttp) | 2 callers | tests (2) / tests (2) | kt/src/Use.kt:open | 202 | 60 / 169 / 1141 |
| php | 2/3 / 2/4 / 2491/3211 (laravel-framework) | 2 callers | tests (1) / tests (1) | php/Use.php:open | 192 | 70 / 160 / 290 |
| ruby | 2/3 / 2/4 / 1663/1797 (rubocop) | 2 callers | tests (1) / tests (1) | rb/use.rb:open | 161 | 40 / 129 / 259 |
| rust | 3/3 / 1/7 / 78/105 (ripgrep) | 4 callers | tests (1) / tests (1) | src/util.rs:add | 208 | 69 / 178 / 768 |
| swift | 1/3 / 2/5 / 83/101 (Alamofire) | 1 callers | tests (1) / tests (1) | Tests/AppTests/BoxTests.swift:open | 212 | 64 / 179 / 309 |
| shell | 1/2 / 1/2 / 0/8 (nvm) | no contract change in this probe | none (0) / none (0) | none | 94 | 17 / 76 / 206 |
| powershell | 1/2 / 1/2 / not measured | 1 callers | none (0) / none (0) | sh/main.ps1 (the changed function) | 118 | 21 / 88 / 218 |
| css | 1/2 / 1/2 / not measured | no contract change in this probe | none (0) / none (0) | none | 96 | 22 / 94 / 224 |
| sql | 0/2 / 0/1 / not measured | 0 callers | all (17) / all (17) | none | no result: no result (exit 2) | 21 / 103 / 233 |
| docker | 2/2 / 0/1 / not measured | 0 callers | none (0) / none (0) | none | 173 | 25 / 144 / 681 |
| proto | 1/2 / 1/3 / not measured | 0 callers | tests (1) / tests (1) | none | 299 | 64 / 244 / 374 |
| graphql | 0/2 / 1/3 / not measured | 0 callers | all (17) / all (17) | none | 179 | 30 / 140 / 270 |
| pyi | 1/2 / 0/2 / not measured | 1 callers | tests (1) / tests (1) | none | 195 | 39 / 164 / 294 |
| c | 3/3 / 2/4 / 728/848 (redis) | 3 callers | tests (1) / tests (1) | src/box.c:box_open | 220 | 58 / 190 / 958 |
| terraform | 2/3 / 2/3 / not measured | 0 callers | tests (1) / tests (1) | none | 198 | 71 / 172 / 841 |
| cobol | 2/3 / 1/2 / not measured | no contract change in this probe | tests (1) / tests (1) | none | 176 | 109 / 158 / 803 |
| sfc | 0/3 / 1/2 / not measured | 0 callers | tests (1) / tests (1) | none | 178 | 70 / 147 / 277 |

Extra probes (sample at `b37d1929`, rco `3ff9844`), because the first sample change for these languages was a body-only edit with no contract change:

- Go: changing `Add(a, b int)` to `Add(a, b, c int)` gives 1 changed function with 2 callers (`go/util/ext_test.go:3`, `go/util/util_test.go:3`); `go/main.go`, which calls it from another package, is not listed.
- shell: renaming `add` to `plus` gives 1 removed function with the caller `sh/main.sh:2` and 1 added function with none.
- CSS: adding a rule `.more` gives 1 added field whose only caller is its own file `css/b.css:2`.
- COBOL: adding a paragraph `1000-NEW` and a `PERFORM` gives 1 added procedure and no caller.
- `rco baseline --last 1` on SQL exits 2 ("no code commit to estimate") on `f48a51e` and `3ff9844`.

`rco verify` takes captured outputs and does not depend on a language. On the sample at `3ff9844`: `--schema` exit 0 with 0 findings; `--openapi` exit 0 with 0 findings; `--help-text cli.py run=FILE` exit 0 with 0 findings (`--help-text run=FILE` exits 2, "no command 'run' in the map", because the Python command key is `cli.py run`). Languages other than SQL (schema) and Python (OpenAPI, help text) have nothing for `verify` to read: not measured per language, for that reason.

`merge-check` on the sample (two branches): 18 impacted changes at `3ff9844`, the same 18 at `f48a51e`, with the same impacted files. `--order` exits 1.

Scanner fingerprint keys (13: c, csharp, css, go, java, js, kotlin, php, ruby, rust, sh, swift, plain) are read from the registry. The savings from `rco fingerprint` per language are not measured: only this repository has a `[[tests.fingerprint]]` entry, and a per-language measurement needs a repository for each language with such an entry.

### Edge coverage on real repositories (files with at least one outgoing in-repo edge, `3ff9844`)

| language | repo `HEAD` | files with an edge | edges |
|---|---|---|---|
| python | django `c896b3e53` | 2131 of 2943 | 9,052 |
| js | vite `7d0c054f4` | 639 of 1652 | 1,955 |
| go | cli `aec380891` | 844 of 1131 | 3,849 |
| java | guava `cdb3863e0` | 3130 of 3258 | 21,160 |
| csharp | Newtonsoft.Json `52fa3aef1` | 740 of 951 | 5,874 |
| kotlin | okhttp `b7d98b0c8` | 529 of 576 | 4,483 |
| php | laravel-framework `1f4b7cde5` | 2491 of 3211 | 11,465 |
| ruby | rubocop `66964fd16` | 1663 of 1797 | 4,270 |
| rust | ripgrep `3e85c6c14` | 78 of 105 | 310 |
| swift | Alamofire `d0c82bba2` | 83 of 101 | 411 |
| shell | nvm `eb0c8b95c` | 0 of 8 | 0 |
| c | redis `15d19442c` | 728 of 848 | 2,565 |

The file sets are `.ts .js .mts .tsx` for JS/TS and `.c .h` for C, so the JS/TS count differs from the 0.1.8 run (300 of 614 `.ts` files). ripgrep gives 78 of 105 `.rs` files on `f48a51e` and `3ff9844`.


## Doc links (new in 0.2.3, off by default)

`rco map --docs` adds a `docs` pointer (`path:start-end`) to each map node whose exact name a README, a `docs/` Markdown file or a Python docstring writes as code. `--doc-text` prints the linked spans. `rco diff --stale-docs` lists the doc spans that name a changed or removed contract and that the diff did not touch. `rco map --doc-refs` reports doc mentions of flags and commands that do not exist, commands and flags no doc names, and the share of public contracts and doc sections with an exact link. A name that appears on more than 3 nodes is ambiguous and links to none.

**Default output is unchanged.** With no flag, `rco map` JSON at HEAD was byte for byte the same on `f48a51e` and `3ff9844` in 14 of 14 repositories, and `rco diff BASE HEAD` JSON on the 10 replay commits of each repository was byte for byte the same (same exit code, same bytes) in 140 of 140 runs. The sample's `tree`, `diff`, `tests`, `merge-check` and `verify` reports differ between the shas only in the commit hashes of the sample repository.

**Link coverage on real repositories, by language** (`rco map --doc-refs` at HEAD; public contracts with an exact doc link over public contracts of that language; a repository's other languages are in the repository table below). Languages with no pinned repository, and the three with no linkable contract kind (PowerShell, CSS, SQL), have no real-repository figure: not measured.

| language | repo | linked / total (real) | sample, docs naming every contract (linked / total) |
|---|---|---|---|
| python | django | 159 / 8,229 | 0 / 10 |
| js | vite | 195 / 1,357 | 0 / 3 |
| go | cli | 157 / 6,907 | 0 / 6 |
| java | guava | 0 / 12,909 | 0 / 3 |
| csharp | Newtonsoft.Json | 5 / 5,658 | 0 / 4 |
| kotlin | okhttp | 218 / 5,330 | 0 / 7 |
| php | laravel-framework | 7 / 15,290 | 0 / 7 |
| ruby | rubocop | 0 / 3,876 | 0 / 2 |
| rust | ripgrep | 12 / 2,076 | 0 / 5 |
| swift | Alamofire | 9 / 598 | 0 / 3 |
| shell | nvm | 0 / 198 | 0 / 2 |
| powershell | - | not measured (no pinned repo) | not listed by `--doc-refs` |
| css | - | not measured (no pinned repo) | not listed by `--doc-refs` |
| sql | - | not measured (no pinned repo) | not listed by `--doc-refs` |
| docker | - | not measured (no pinned repo) | 1 / 3 |
| proto | - | not measured (no pinned repo) | 2 / 5 |
| graphql | - | not measured (no pinned repo) | 0 / 3 |
| pyi | - | not measured (no pinned repo) | 0 / 5 |
| c | redis | 129 / 6,896 | 2 / 4 |
| terraform | - | not measured (no pinned repo) | 2 / 3 |
| cobol | - | not measured (no pinned repo) | 1 / 3 |
| sfc | - | not measured (no pinned repo) | 0 / 6 |

Reading the table: most public contracts have no exact-name link, as the changelog says. No claim is made here about why a given repository's coverage is low. The sample column is an upper-bound probe: one `docs/api.md` named every class, function and method of each language's sample file as code, and `--doc-refs` linked only some of them. The sample uses the same names (`Box`, `add`, `open`) in many languages, and a name on more than 3 nodes is ambiguous by rule, so the low sample figures say little about those languages.

**By repository** (HEAD of each pinned repository; `--docs` tokens are the whole-repository map JSON, `tiktoken o200k_base`).

| repo | doc sections linked / total | dead refs | commands and flags no doc names | contracts linked / total, by language | map JSON tokens plain | with `--docs` | change | stale-doc entries over the last 10 commits: changed contracts / entries / commits with an entry |
|---|---|---|---|---|---|---|---|---|
| django | 0 / 10 | 0 | 19 | js 0/16, python 159/8,229, sh 0/1 | 1,948,255 | 1,953,097 | +0.2% | 12 / 0 / 0 |
| transformers | 3,591 / 14,348 | 0 | 1,859 | docker 0/20, python 3464/42,921 | 5,344,826 | 6,031,150 | +12.8% | 232 / 15 / 3 |
| vite | 159 / 760 | 0 | 12 | js 195/1,357, sfc 0/9 | 348,885 | 361,292 | +3.6% | 8 / 0 / 0 |
| cli | 99 / 324 | 1 | 907 | go 157/6,907, js 19/209, proto 0/15, sh 1/92 | 467,516 | 474,472 | +1.5% | 21 / 0 / 0 |
| guava | 0 / 11 | 0 | 0 | java 0/12,909 | 1,330,424 | 1,330,424 | +0.0% | 18 / 0 / 0 |
| Newtonsoft.Json | 2 / 6 | 0 | 0 | csharp 5/5,658 | 302,375 | 302,490 | +0.0% | 178 / 0 / 0 |
| serilog | 3 / 7 | 0 | 0 | csharp 5/223 | 68,141 | 68,265 | +0.2% | 18 / 0 / 0 |
| okhttp | 98 / 281 | 0 | 0 | java 0/174, kotlin 218/5,330 | 304,548 | 314,563 | +3.3% | 31 / 5 / 1 |
| laravel-framework | 2 / 11 | 0 | 0 | docker 0/5, php 7/15,290, sh 0/2 | 1,399,701 | 1,399,938 | +0.0% | 63 / 0 / 0 |
| rubocop | 0 / 14 | 0 | 0 | ruby 0/3,876 | 284,477 | 284,477 | +0.0% | 1 / 0 / 0 |
| ripgrep | 5 / 63 | 0 | 0 | ruby 0/2, rust 12/2,076, sh 0/11 | 89,870 | 90,186 | +0.4% | 43 / 0 / 0 |
| Alamofire | 2 / 24 | 0 | 0 | js 0/8, swift 9/598 | 107,823 | 108,010 | +0.2% | 11 / 0 / 0 |
| nvm | 0 / 61 | 0 | 0 | docker 0/2, sh 0/198 | 37,366 | 37,366 | +0.0% | 6 / 0 / 0 |
| redis | 56 / 213 | 0 | 50 | c 129/6,896, docker 0/1, js 0/1, python 4/187, ruby 0/18, sh 0/25 | 560,319 | 567,439 | +1.3% | 5 / 0 / 0 |

Totals over the 14 repositories: 647 changed or removed contracts in 140 replay commits, 20 stale-doc entries, 4 commits with at least one entry (on transformers, okhttp; the other repositories listed none). `rco diff --stale-docs` exited with the same code as the plain `rco diff` on 140 of 140 commits.

Precision of the links and of the stale-doc entries was not measured: that needs a person to label a sample, and nothing here was labelled. The cold-agent check (does a fresh agent do better with the pointers) was not measured either. A claim of a link's correctness, or of the number of stale docs missed, is not made here.

**Stale-doc probe on the sample** (docs naming every contract, then the sample's `pr contract changes` commit applied on top): 18 contracts changed across the languages. Two of them had an exact doc link (Docker `CMD`, C `box_open`), and both were listed with their doc line. The other 16 had none: their names are ambiguous in the sample, or the changed node is a `field` or `column`, which is not a linked kind.

**`--doc-text` size** (markdown map, whole repository): vite 114,205 tokens plain, 139,127 with `--doc-text` (+24,922, +21.8%); okhttp 126,698 plain, 142,514 with `--doc-text` (+15,816, +12.5%). Link pointers alone (`--docs`, JSON) changed the map by +0.0% to +12.8% on the repositories above (table). Time of `--docs` and `--doc-refs`: 0.5 to 4.1 s on the 13 repositories other than transformers (18.6 s), run on a warm facts database after a cold `map`; they were not timed in the speed table.

## Speed: wall seconds, median, 0.2.2 (`f48a51e`) and 0.2.3 (`3ff9844`)

Peak MB is the larger sample. `exit` is the same on both shas in every row (`diff` and `merge-check` exit 1 when they find changes). A change is marked only when it is over 10 percent and over 0.2 s.

| language / repo | command | state | n | 0.2.2 s | 0.2.3 s | change | peak MB 0.2.2 / 0.2.3 |
|---|---|---|---|---|---|---|---|
| polyglot sample | map | cold | 3 | 0.76 | 0.75 | -1% | 104 / 105 |
| polyglot sample | map | warm_same | 3 | 0.44 | 0.46 | +5% | 104 / 105 |
| polyglot sample | tests | cold | 3 | 0.46 | 0.47 | +2% | 29 / 29 |
| polyglot sample | tests | warm_same | 3 | 0.22 | 0.21 | -5% | 28 / 28 |
| polyglot sample | diff | cold | 3 | 0.8 | 0.76 | -5% | 29 / 29 |
| polyglot sample | diff | warm_same | 3 | 0.19 | 0.19 | +0% | 28 / 28 |
| polyglot sample | forest | cold | 3 | 0.7 | 0.7 | +0% | 28 / 28 |
| polyglot sample | forest | warm_same | 3 | 0.19 | 0.19 | +0% | 28 / 28 |
| polyglot sample | preload | cold | 3 | 0.9 | 0.85 | -6% | 29 / 30 |
| polyglot sample | preload | warm_same | 3 | 0.18 | 0.18 | +0% | 27 / 27 |
| Python django | map | cold | 1 | 5.04 | 5.37 | +7% | 350 / 350 |
| Python django | map | warm_same | 1 | 2.05 | 1.89 | -8% | 251 / 251 |
| Python django | tests | cold | 1 | 87.79 | 20.36 | -77% (faster) | 347 / 348 |
| Python django | tests | warm_same | 1 | 79.27 | 9.24 | -88% (faster) | 338 / 340 |
| Python django | diff | cold | 1 | 1.23 | 0.95 | -23% (faster) | 81 / 81 |
| Python django | diff | warm_same | 1 | 0.52 | 0.53 | +2% | 78 / 78 |
| Python django | forest | cold | 1 | 4.41 | 4.0 | -9% | 135 / 135 |
| Python django | forest | warm_same | 1 | 1.54 | 1.6 | +4% | 122 / 122 |
| Python django | preload | cold | 1 | 47.2 | 37.8 | -20% (faster) | 148 / 145 |
| Python django | preload | warm_same | 1 | 0.65 | 0.68 | +5% | 102 / 102 |
| JS/TS vite | map | cold | 2 | 1.86 | 1.8 | -3% | 229 / 229 |
| JS/TS vite | map | warm_same | 2 | 0.94 | 0.97 | +3% | 156 / 156 |
| JS/TS vite | tests | cold | 2 | 1.11 | 1.09 | -2% | 49 / 49 |
| JS/TS vite | tests | warm_same | 2 | 0.76 | 0.75 | -1% | 47 / 47 |
| JS/TS vite | diff | cold | 2 | 0.86 | 0.82 | -5% | 41 / 42 |
| JS/TS vite | diff | warm_same | 2 | 0.56 | 0.51 | -9% | 40 / 41 |
| JS/TS vite | forest | cold | 2 | 1.63 | 1.51 | -7% | 67 / 71 |
| JS/TS vite | forest | warm_same | 2 | 0.65 | 0.65 | +0% | 61 / 61 |
| JS/TS vite | preload | cold | 2 | 6.54 | 6.63 | +1% | 121 / 119 |
| JS/TS vite | preload | warm_same | 2 | 0.3 | 0.27 | -10% | 44 / 44 |
| Go cli | map | cold | 3 | 2.21 | 2.23 | +1% | 321 / 321 |
| Go cli | map | warm_same | 3 | 0.83 | 0.92 | +11% | 157 / 156 |
| Go cli | tests | cold | 3 | 1.15 | 1.15 | +0% | 50 / 50 |
| Go cli | tests | warm_same | 3 | 0.6 | 0.63 | +5% | 49 / 50 |
| Go cli | diff | cold | 3 | 0.34 | 0.34 | +0% | 51 / 51 |
| Go cli | diff | warm_same | 3 | 0.27 | 0.27 | +0% | 51 / 51 |
| Go cli | forest | cold | 3 | 1.72 | 1.73 | +1% | 77 / 77 |
| Go cli | forest | warm_same | 3 | 0.62 | 0.62 | +0% | 77 / 77 |
| Go cli | preload | cold | 3 | 5.33 | 5.26 | -1% | 207 / 207 |
| Go cli | preload | warm_same | 3 | 0.38 | 0.36 | -5% | 58 / 59 |
| Java guava | map | cold | 1 | 9.25 | 9.02 | -2% | 611 / 609 |
| Java guava | map | warm_same | 1 | 1.46 | 1.39 | -5% | 235 / 236 |
| Java guava | tests | cold | 1 | 13.19 | 13.67 | +4% | 282 / 283 |
| Java guava | tests | warm_same | 1 | 1.4 | 1.38 | -1% | 84 / 84 |
| Java guava | diff | cold | 1 | 5.21 | 5.38 | +3% | 82 / 81 |
| Java guava | diff | warm_same | 1 | 0.62 | 0.66 | +6% | 78 / 78 |
| Java guava | forest | cold | 1 | 6.14 | 6.07 | -1% | 108 / 108 |
| Java guava | forest | warm_same | 1 | 1.2 | 1.15 | -4% | 93 / 94 |
| Java guava | preload | cold | 1 | 8.41 | 8.54 | +2% | 412 / 407 |
| Java guava | preload | warm_same | 1 | 0.51 | 0.48 | -6% | 88 / 88 |
| C# Newtonsoft.Json | map | cold | 2 | 2.26 | 2.36 | +4% | 244 / 244 |
| C# Newtonsoft.Json | map | warm_same | 2 | 0.87 | 0.85 | -2% | 141 / 143 |
| C# Newtonsoft.Json | tests | cold | 2 | 2.19 | 2.23 | +2% | 129 / 129 |
| C# Newtonsoft.Json | tests | warm_same | 2 | 0.59 | 0.6 | +2% | 51 / 51 |
| C# Newtonsoft.Json | diff | cold | 2 | 4.04 | 4.08 | +1% | 54 / 54 |
| C# Newtonsoft.Json | diff | warm_same | 2 | 0.35 | 0.4 | +14% | 45 / 45 |
| C# Newtonsoft.Json | forest | cold | 2 | 3.12 | 3.24 | +4% | 69 / 70 |
| C# Newtonsoft.Json | forest | warm_same | 2 | 0.54 | 0.58 | +7% | 59 / 59 |
| C# Newtonsoft.Json | preload | cold | 2 | 3.94 | 3.79 | -4% | 151 / 151 |
| C# Newtonsoft.Json | preload | warm_same | 2 | 0.31 | 0.32 | +3% | 47 / 48 |
| C# serilog | map | cold | 3 | 0.89 | 0.93 | +4% | 123 / 124 |
| C# serilog | map | warm_same | 3 | 0.48 | 0.47 | -2% | 109 / 109 |
| C# serilog | tests | cold | 3 | 0.47 | 0.5 | +6% | 42 / 42 |
| C# serilog | tests | warm_same | 3 | 0.26 | 0.25 | -4% | 32 / 31 |
| C# serilog | diff | cold | 3 | 0.96 | 0.9 | -6% | 31 / 32 |
| C# serilog | diff | warm_same | 3 | 0.21 | 0.21 | +0% | 29 / 29 |
| C# serilog | forest | cold | 3 | 0.93 | 0.95 | +2% | 32 / 33 |
| C# serilog | forest | warm_same | 3 | 0.24 | 0.24 | +0% | 31 / 31 |
| C# serilog | preload | cold | 3 | 1.37 | 1.32 | -4% | 45 / 44 |
| C# serilog | preload | warm_same | 3 | 0.18 | 0.19 | +6% | 29 / 30 |
| Kotlin okhttp | map | cold | 2 | 1.69 | 1.87 | +11% | 197 / 198 |
| Kotlin okhttp | map | warm_same | 2 | 0.73 | 0.83 | +14% | 134 / 135 |
| Kotlin okhttp | tests | cold | 2 | 1.56 | 1.3 | -17% (faster) | 90 / 90 |
| Kotlin okhttp | tests | warm_same | 2 | 0.43 | 0.48 | +12% | 45 / 45 |
| Kotlin okhttp | diff | cold | 2 | 0.25 | 0.25 | +0% | 37 / 37 |
| Kotlin okhttp | diff | warm_same | 2 | 0.24 | 0.27 | +13% | 37 / 37 |
| Kotlin okhttp | forest | cold | 2 | 2.37 | 2.34 | -1% | 50 / 50 |
| Kotlin okhttp | forest | warm_same | 2 | 0.45 | 0.46 | +2% | 47 / 47 |
| Kotlin okhttp | preload | cold | 2 | 3.73 | 3.8 | +2% | 103 / 103 |
| Kotlin okhttp | preload | warm_same | 2 | 0.28 | 0.3 | +7% | 42 / 42 |
| PHP laravel-framework | map | cold | 1 | 7.13 | 7.07 | -1% | 522 / 522 |
| PHP laravel-framework | map | warm_same | 1 | 1.55 | 1.56 | +1% | 244 / 245 |
| PHP laravel-framework | tests | cold | 1 | 9.15 | 9.2 | +1% | 299 / 299 |
| PHP laravel-framework | tests | warm_same | 1 | 1.18 | 1.25 | +6% | 86 / 85 |
| PHP laravel-framework | diff | cold | 1 | 15.16 | 15.49 | +2% | 77 / 77 |
| PHP laravel-framework | diff | warm_same | 1 | 0.4 | 0.4 | +0% | 69 / 70 |
| PHP laravel-framework | forest | cold | 1 | 16.52 | 16.79 | +2% | 117 / 117 |
| PHP laravel-framework | forest | warm_same | 1 | 1.3 | 1.29 | -1% | 100 / 100 |
| PHP laravel-framework | preload | cold | 1 | 22.64 | 23.06 | +2% | 327 / 326 |
| PHP laravel-framework | preload | warm_same | 1 | 0.53 | 0.58 | +9% | 92 / 92 |
| Ruby rubocop | map | cold | 2 | 4.21 | 4.21 | +0% | 311 / 309 |
| Ruby rubocop | map | warm_same | 2 | 0.91 | 0.96 | +5% | 153 / 154 |
| Ruby rubocop | tests | cold | 2 | 5.28 | 5.57 | +5% | 198 / 198 |
| Ruby rubocop | tests | warm_same | 2 | 0.85 | 0.87 | +2% | 64 / 64 |
| Ruby rubocop | diff | cold | 2 | 6.85 | 6.78 | -1% | 58 / 58 |
| Ruby rubocop | diff | warm_same | 2 | 0.38 | 0.38 | +0% | 56 / 56 |
| Ruby rubocop | forest | cold | 2 | 6.85 | 6.92 | +1% | 67 / 67 |
| Ruby rubocop | forest | warm_same | 2 | 0.61 | 0.62 | +2% | 63 / 63 |
| Ruby rubocop | preload | cold | 2 | 7.77 | 7.75 | -0% | 196 / 196 |
| Ruby rubocop | preload | warm_same | 2 | 0.3 | 0.28 | -7% | 56 / 57 |
| Rust ripgrep | map | cold | 3 | 1.54 | 1.5 | -3% | 138 / 138 |
| Rust ripgrep | map | warm_same | 3 | 1.06 | 1.02 | -4% | 136 / 135 |
| Rust ripgrep | tests | cold | 3 | 1.43 | 1.49 | +4% | 60 / 60 |
| Rust ripgrep | tests | warm_same | 3 | 1.12 | 1.08 | -4% | 60 / 60 |
| Rust ripgrep | diff | cold | 3 | 0.69 | 0.7 | +1% | 38 / 38 |
| Rust ripgrep | diff | warm_same | 3 | 0.3 | 0.3 | +0% | 37 / 37 |
| Rust ripgrep | forest | cold | 3 | 1.62 | 1.62 | +0% | 41 / 41 |
| Rust ripgrep | forest | warm_same | 3 | 1.0 | 0.98 | -2% | 39 / 39 |
| Rust ripgrep | preload | cold | 3 | 1.81 | 1.96 | +8% | 61 / 68 |
| Rust ripgrep | preload | warm_same | 3 | 0.2 | 0.21 | +5% | 32 / 32 |
| Swift Alamofire | map | cold | 2 | 1.37 | 1.34 | -2% | 154 / 153 |
| Swift Alamofire | map | warm_same | 2 | 0.94 | 1.11 | +18% | 143 / 144 |
| Swift Alamofire | tests | cold | 2 | 1.0 | 0.97 | -3% | 58 / 58 |
| Swift Alamofire | tests | warm_same | 2 | 0.91 | 0.9 | -1% | 55 / 55 |
| Swift Alamofire | diff | cold | 2 | 0.58 | 0.55 | -5% | 33 / 33 |
| Swift Alamofire | diff | warm_same | 2 | 0.25 | 0.25 | +0% | 32 / 32 |
| Swift Alamofire | forest | cold | 2 | 1.42 | 1.41 | -1% | 51 / 51 |
| Swift Alamofire | forest | warm_same | 2 | 0.72 | 0.69 | -4% | 51 / 51 |
| Swift Alamofire | preload | cold | 2 | 2.37 | 2.37 | +0% | 79 / 77 |
| Swift Alamofire | preload | warm_same | 2 | 0.21 | 0.22 | +5% | 32 / 33 |
| shell nvm | map | cold | 3 | 0.74 | 0.81 | +9% | 116 / 117 |
| shell nvm | map | warm_same | 3 | 0.48 | 0.49 | +2% | 110 / 110 |
| shell nvm | tests | cold | 3 | 0.35 | 0.35 | +0% | 43 / 43 |
| shell nvm | tests | warm_same | 3 | 0.23 | 0.25 | +9% | 30 / 30 |
| shell nvm | diff | cold | 3 | 0.65 | 0.7 | +8% | 40 / 40 |
| shell nvm | diff | warm_same | 3 | 0.23 | 0.24 | +4% | 30 / 31 |
| shell nvm | forest | cold | 3 | 0.57 | 0.55 | -4% | 42 / 42 |
| shell nvm | forest | warm_same | 3 | 0.24 | 0.23 | -4% | 31 / 31 |
| shell nvm | preload | cold | 3 | 0.86 | 0.89 | +3% | 44 / 45 |
| shell nvm | preload | warm_same | 3 | 0.2 | 0.21 | +5% | 28 / 28 |
| C redis | map | cold | 1 | 2.6 | 2.54 | -2% | 383 / 384 |
| C redis | map | warm_same | 1 | 0.82 | 0.84 | +2% | 161 / 160 |
| C redis | tests | cold | 1 | 1.47 | 1.42 | -3% | 80 / 80 |
| C redis | tests | warm_same | 1 | 0.76 | 0.76 | +0% | 59 / 60 |
| C redis | diff | cold | 1 | 3.5 | 3.63 | +4% | 87 / 87 |
| C redis | diff | warm_same | 1 | 0.62 | 0.6 | -3% | 68 / 69 |
| C redis | forest | cold | 1 | 2.34 | 2.28 | -3% | 88 / 88 |
| C redis | forest | warm_same | 1 | 0.64 | 0.66 | +3% | 80 / 80 |
| C redis | preload | cold | 1 | 3.74 | 3.52 | -6% | 282 / 282 |
| C redis | preload | warm_same | 1 | 0.33 | 0.34 | +3% | 69 / 70 |

Exit codes were equal in every row: True. Rows marked slower: 0; marked faster: 5; of 140 rows.


## Card 1480: django cold `rco tests`

The 0.2.2 slowdown is fixed at `3ff9844`. Cold `rco tests BASE HEAD` on django (`BASE` is HEAD~3, `c896b3e53`), 2 runs each from an empty facts database and no `.rco`, direct and `--cautious`. Seconds, then output bytes. In every pair the JSON output is byte for byte the same on both shas (`cmp` equal). The last four lines give select, test files selected, test files in the suite and node ids.

```
v022 run1 exit=0 secs=87.3 bytes=481405
v022 run2 exit=0 secs=89.2 bytes=481405
v023 run1 exit=0 secs=19.6 bytes=481405
v023 run2 exit=0 secs=19.8 bytes=481405
v022cautious run1 exit=0 secs=75.1 bytes=491086
v022cautious run2 exit=0 secs=71.2 bytes=491086
v023cautious run1 exit=0 secs=20.2 bytes=491086
v023cautious run2 exit=0 secs=21.1 bytes=491086
v022-1 tests 261 641 nodes 1215
v023-1 tests 261 641 nodes 1215
v022cautious-1 tests 620 641 nodes 1333
v023cautious-1 tests 620 641 nodes 1333
```

| run | 0.2.2 `f48a51e` | 0.2.3 `3ff9844` | output |
|---|---|---|---|
| direct, cold, run 1 / run 2 | 87.3 s / 89.2 s | 19.6 s / 19.8 s | equal, 481,405 bytes |
| `--cautious`, cold, run 1 / run 2 | 75.1 s / 71.2 s | 20.2 s / 21.1 s | equal, 491,086 bytes |
| speed table, cold / warm_same (1 run) | 87.79 s / 79.27 s | 20.36 s / 9.24 s | peak MB 347 / 348 cold |

The 0.2.1 figure in the 0.2.2 remeasure was 21.16 s cold (1 run, `b1a9eb1d`), so 0.2.3 is back at the 0.2.1 level. The selection is unchanged: 261 of 641 test files and 1,215 node ids (620 and 1,333 with `--cautious`).

## Regressions against 0.2.2

None found. Rows in the speed table over 10 percent and over 0.2 s: all are faster (see the table marks). Map savings, test selection and every grid cell match the 0.2.2 run. Default `map` and `diff` output is byte for byte the same on 14 repositories. Peak memory on the rows measured is equal within the noise of one sample.

Not a regression but worth reading, unchanged from 0.2.2: C (redis) saves 54.4% in total and loses on 8 of 10 commits (median -36.9%); Go (cli) wins 4 of 10 with a 0.2% median; django saves 3.3%.

## Cells that changed in the README

Every grid cell and savings figure matched its 0.2.3 measurement. Only the labels changed.

- Savings cells: sha and date now `3ff9844`, 2026-12-05, with a note that `f48a51e` gives the same figures.
- Grid heading, the fingerprint paragraph and the limits paragraph: sha and date updated; link to this file added.
- New paragraph under the grid: doc-link coverage per language, with what was not measured.
- Support matrix: the repo table gains 0.2.3 columns, the source list gains this file (E), and the "Still in process" list names the doc-link measurements that were not done.

## Not measured, and why

| item | reason |
|---|---|
| Replay savings for CSS, SQL, PowerShell, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue, Svelte, Astro | no pinned repository for them in the 0.2.3 set; the older figures stay with their own sha |
| Test selection hits and misses for shell, PowerShell, CSS, SQL | no selection fixture (sample answers `none` or `all`) |
| Test selection on real repositories (fmt, element-plus, skeleton, terraform-aws-vpc) | clones not in the 0.2.3 set |
| Fixture `failed` lists | committed lists used, not re-measured: needs each toolchain, and dotnet, swift, terraform, protoc and kotlinc are not installed |
| `rco verify` per language | the command reads captured outputs, not a language; measured on the sample for `--schema`, `--openapi`, `--help-text` |
| `merge-check` uses for shell | the two-branch run changed no shell function |
| Fingerprint savings per language | only this repository has a `[[tests.fingerprint]]` entry |
| `lines` on languages other than Python and `.pyi` | measured: always absent (0 nodes on every fixture and real repo) |
| `rco suspects` | outside the per-language grid; measured in its own README section |
| Speed per language for CSS, SQL, PowerShell, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue, Svelte, Astro | no pinned repository; the polyglot sample is one repository, so it gives one row for all of them |
| Speed on transformers | not in the speed set (as in 0.2.2); the replay row above is measured |
| `merge-check` speed | skipped in this pass; `docs/baseline/perf-022.md` has it for 8 repos |
| Doc-link precision (links and stale-doc entries) | needs a labelled sample; none was labelled |
| Doc-link cold-agent check | needs fresh agents on frozen tasks; not run in this pass |
| Doc-link coverage for languages with no pinned repository, and for PowerShell, CSS and SQL | no real repository; `--doc-refs` lists no linkable kind for the last three |
| `--doc-text` size beyond vite and okhttp | not run on the other repositories |
| Speed of `--docs`, `--doc-refs` and `--stale-docs` in the speed table | only wall seconds on a warm database were taken (see the doc links section) |
