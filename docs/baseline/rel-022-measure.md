# rco 0.2.2 remeasure: every language and command at `f48a51e`

Measured on 2026-12-04 (America/Los_Angeles). The tip is `f48a51e` of release/0.2.2, with the parity pull requests #269, #270, #271, #274, #275, #277 and #291 landed. The 0.2.1 side is `b1a9eb1d`, the fold before them. Both print `rco 0.2.1`, so every figure here names a sha, never a version. Only measured numbers are in this file. A cell with no number says `not measured` and why. Raw run files are held by the auditor desk, and the tables below are the record.

Box: 8 CPUs, shared with other jobs, Python 3.13. Speed differences under about 10 percent, or under 0.2 s, are noise.

## What was measured, and how

- **Map savings** (replay): the last 10 code commits of each pinned repository at its checked-out HEAD. Without rco: the changed files, the in-repo files they import (one hop) and the importers of any file whose public signature changed. With rco: the `rco map --for CHANGED` JSON (no token budget, the 0.2.1 default) plus the changed files. A commit where rco sends no map is a tie. Tokens: tiktoken `o200k_base`. W/T/L is win, tie, loss. The same script ran on both shas, so each row compares like for like. The older figures in the README (`8730f35`, `7cbc034` and others) used a markdown pack with a 12000-token budget, so they are not comparable to these.
- **Test selection**: `tools/select_truth.py` fixtures, 18 languages. Each mutation is committed alone and `rco tests` is scored against the `failed` list in the fixture's `truth.json` (the test files whose command failed with that one change). A miss is a failed test file the selection left out; a run-all answer counts as selecting the suite. The `failed` lists are the committed ones. They were not re-measured here, because that needs each language's toolchain.
- **Grid cells**: three sources, named in each row. `sample` is the polyglot sample repo (one class, function and test per language, two commits, sha `262451de`) run with `rco` at `f48a51e`. `fixture` is `tests/fixtures/contracts/LANG` at `f48a51e`. `real` is files of a pinned repository at its HEAD. `rco tree`, `map --for`, `forest` edges, `diff --worktree`, `tests --worktree --list`, `merge-check` and `baseline --last 1` were run on each.
- **Speed**: wall time of one command, cold (no facts database, no `.rco`) and `warm_same` (one untimed run first on the same database), each command with its own `RCO_FACTS_DB`. Both shas alternate per repetition. `BASE` is HEAD~3 (HEAD~1 in the sample). Repetitions per cell: 3 for the sample, ripgrep, cli, nvm and serilog; 2 for Newtonsoft.Json, okhttp, Alamofire, vite and rubocop; 1 for redis, django, guava and laravel-framework.

## Map savings: last 10 commits, 0.2.1 (`b1a9eb1d`) and 0.2.2 (`f48a51e`)

| language | repo `HEAD` | total saved 0.2.1 | total saved 0.2.2 | median 0.2.1 | median 0.2.2 | W/T/L 0.2.1 | W/T/L 0.2.2 | with-rco tokens 0.2.1 | with-rco tokens 0.2.2 |
|---|---|---|---|---|---|---|---|---|---|
| Python | django `c896b3e53` | 3.4% | 3.3% | -0.1% | -0.1% | 4/0/6 | 4/0/6 | 735,421 | 736,264 |
| Python | transformers `e5bbd1d6f` | 36.5% | 36.4% | 28.6% | 28.5% | 10/0/0 | 10/0/0 | 2,168,530 | 2,171,386 |
| JS/TS | vite `7d0c054f4` | 61.0% | 60.8% | 62.1% | 61.9% | 7/3/0 | 7/3/0 | 384,807 | 385,966 |
| Go | cli `aec380891` | 70.5% | 70.2% | 1.4% | 0.2% | 4/0/6 | 4/0/6 | 649,779 | 656,360 |
| Java | guava `cdb3863e0` | 58.6% | 58.5% | 65.5% | 65.3% | 8/0/2 | 8/0/2 | 659,058 | 660,861 |
| C# | Newtonsoft.Json `52fa3aef1` | 63.8% | 63.7% | 69.9% | 69.8% | 10/0/0 | 10/0/0 | 974,272 | 975,971 |
| C# | serilog `43105b350` | 36.6% | 36.2% | 38.4% | 38.0% | 8/0/2 | 7/0/3 | 192,330 | 193,395 |
| Kotlin (with Java) | okhttp `b7d98b0c8` | 29.3% | 28.3% | 32.7% | 31.9% | 7/0/3 | 7/0/3 | 592,382 | 600,927 |
| PHP | laravel-framework `1f4b7cde5` | 21.1% | 19.8% | 28.6% | 27.1% | 8/0/2 | 8/0/2 | 719,218 | 731,341 |
| Ruby | rubocop `66964fd16` | 23.5% | 23.1% | 9.6% | 9.3% | 7/0/3 | 7/0/3 | 216,718 | 217,843 |
| Rust | ripgrep `3e85c6c14` | 35.3% | 35.3% | 49.3% | 49.3% | 6/3/1 | 6/3/1 | 598,594 | 598,886 |
| Swift | Alamofire `d0c82bba2` | 37.6% | 37.0% | 41.2% | 40.5% | 9/0/1 | 9/0/1 | 527,437 | 531,864 |
| shell | nvm `eb0c8b95c` | 0.0% | 0.0% | 0.0% | 0.0% | 0/10/0 | 0/10/0 | 649,529 | 649,529 |
| C | redis `15d19442c` | 54.4% | 54.4% | -37.0% | -36.9% | 2/0/8 | 2/0/8 | 2,162,737 | 2,162,504 |

Without-rco tokens are the same on both shas for every repo (the commits and the method did not change). The with-rco side grew on every repo (on serilog by 64 to 136 tokens per commit): the map JSON now lists more extractor versions (extractors `click`, `gocli`, `javacli`, `javahttp`, `jscli`, `jshttp`, `kotlincli` and others are new) and C# members carry a `vis` attribute. On serilog at `6c3fbcf6` that is 358 more characters in a 15,540-character map. A commit whose files are small now tips from win to loss (serilog, 8/0/2 to 7/0/3). Languages with no pinned repository on the box (SQL, PowerShell, CSS, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue/Svelte/Astro) were not replayed: see the unmeasured list.

## Test selection: fixtures, 0.2.1 (`b1a9eb1d`) and 0.2.2 (`f48a51e`)

`direct` is the 0.2.2 default (test functions that name a changed function, class or constant, and callers). `cautious` is `rco tests --cautious`. `selected` is the sum over mutations of test files selected, out of mutations times suite size.

| language | mutations | failing test files | hit 0.2.1 | miss 0.2.1 | selected 0.2.1 | hit 0.2.2 direct | miss 0.2.2 direct | selected 0.2.2 direct | selected 0.2.2 cautious | mutations with `file::name` ids (0.2.1 / 0.2.2) |
|---|---|---|---|---|---|---|---|---|---|---|
| c | 7 | 9 | 9 | 0 | 14/14 | 9 | 0 | 14/14 | 14/14 | 0 / 0 |
| cobol | 10 | 12 | 12 | 0 | 13/30 | 12 | 0 | 13/30 | 13/30 | 0 / 0 |
| csharp | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| docker | 3 | 3 | 3 | 0 | 4/9 | 3 | 0 | 3/9 | 4/9 | 3 / 3 |
| go | 4 | 6 | 6 | 0 | 8/16 | 6 | 0 | 8/16 | 8/16 | 0 / 4 |
| graphql | 1 | 1 | 1 | 0 | 1/2 | 1 | 0 | 1/2 | 1/2 | 0 / 0 |
| java | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| js | 4 | 7 | 7 | 0 | 8/16 | 7 | 0 | 8/16 | 8/16 | 0 / 3 |
| kotlin | 4 | 7 | 7 | 0 | 16/16 | 7 | 0 | 16/16 | 16/16 | 0 / 0 |
| php | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| proto | 4 | 4 | 4 | 0 | 7/20 | 4 | 0 | 7/20 | 7/20 | 0 / 0 |
| pyi | 1 | 1 | 1 | 0 | 2/3 | 1 | 0 | 2/3 | 2/3 | 0 / 0 |
| python | 6 | 9 | 9 | 0 | 9/24 | 9 | 0 | 9/24 | 9/24 | 6 / 6 |
| ruby | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| rust | 7 | 8 | 8 | 0 | 16/21 | 8 | 0 | 16/21 | 16/21 | 0 / 4 |
| sfc | 9 | 10 | 10 | 0 | 10/36 | 10 | 0 | 10/36 | 10/36 | 0 / 1 |
| swift | 4 | 7 | 7 | 0 | 7/16 | 7 | 0 | 7/16 | 7/16 | 0 / 0 |
| terraform | 9 | 13 | 13 | 0 | 34/45 | 13 | 0 | 34/45 | 34/45 | 0 / 0 |

Total: 89 mutations, 125 failing test files. Hits 0.2.1 125, 0.2.2 direct 125. Misses 0.2.1 0, 0.2.2 direct 0, 0.2.2 cautious 0. No selection ran the whole suite on any mutation in either version. The selected counts are the same in both versions for every language except Docker (4 of 9 in 0.2.1, 3 of 9 in 0.2.2 direct, 4 of 9 cautious); otherwise only the ids narrowed.

Test-function ids (`path::name`) come back in 0.2.2 for Python (as in 0.2.1), Go, JS/TS and Rust on these fixtures; the SFC fixture gets one through its `.ts` test. Java has code for it (`java_nodes.py`) but no fixture mutation narrows, because no fixture test body names a changed method. A hand-made probe (one Java method changed, two `@Test` methods) selected `BoxTest.java::testOpen` only, in `direct` and `cautious`. Kotlin, C#, PHP, Ruby, Swift, C and the other languages return whole test files.

Not scored: shell, PowerShell and CSS have no test-file pattern (the sample returns `none`). SQL and GraphQL: a change selects every test when no code file names it (the sample returns `all`, 17 test files). These four have no fixture, so their hits and misses are not measured. Selection on real repositories (fmt, element-plus, skeleton, terraform-aws-vpc) was not re-run: the clones are not on the box.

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

Real repositories for the `r` cells (about 12 files each, at `f48a51e`): python django `c896b3e53`; js vite `7d0c054f4`; go cli `aec380891`; java guava `cdb3863e0`; csharp Newtonsoft.Json `52fa3aef1`; kotlin okhttp `b7d98b0c8`; php laravel-framework `1f4b7cde5`; ruby rubocop `66964fd16`; rust ripgrep `3e85c6c14`; swift Alamofire `d0c82bba2`; shell nvm `eb0c8b95c`; c redis `15d19442c`. PowerShell shares the shell fixture (`sh`) and has no pinned repository. Note the `sh` fixture holds one shell function, so the PowerShell kinds come from the sample only.

### Commands (sample at `262451de` run with rco `f48a51e`, plus fixture and real edge counts)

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

Extra probes (sample at `262451de`, rco `f48a51e`), because the first sample change for these languages was a body-only edit with no contract change:

- Go: changing `Add(a, b int)` to `Add(a, b, c int)` gives 1 changed function with 2 callers (`go/util/ext_test.go:3`, `go/util/util_test.go:3`); `go/main.go`, which calls it from another package, is not listed.
- shell: renaming `add` to `plus` gives 1 removed function with the caller `sh/main.sh:2` and 1 added function with none.
- CSS: adding a rule `.more` gives 1 added field whose only caller is its own file `css/b.css:2`.
- COBOL: adding a paragraph `1000-NEW` and a `PERFORM` gives 1 added procedure and no caller.
- `rco baseline --last 1` on SQL exits 2 ("no code commit to estimate") on both shas.

`rco verify` takes captured outputs and does not depend on a language. On the sample at `f48a51e`: `--schema` exit 0 with 0 findings; `--openapi` exit 0 with 0 findings; `--help-text cli.py run=FILE` exit 0 with 0 findings (`--help-text run=FILE` exits 2, "no command 'run' in the map", because the Python command key is `cli.py run`). Languages other than SQL (schema) and Python (OpenAPI, help text) have nothing for `verify` to read: not measured per language, for that reason.

`merge-check` on the sample (two branches): 18 impacted changes in 0.2.2, 17 in 0.2.1; the difference is PHP (`php/Use.php:open`). `--order` exits 0.

Scanner fingerprint keys (13: c, csharp, css, go, java, js, kotlin, php, ruby, rust, sh, swift, plain) are read from the registry. The savings from `rco fingerprint` per language are not measured: only this repository has a `[[tests.fingerprint]]` entry, and a per-language measurement needs a repository for each language with such an entry.

### Edge coverage on real repositories (files with at least one outgoing in-repo edge, `f48a51e`)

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

The file sets are `.ts .js .mts .tsx` for JS/TS and `.c .h` for C, so the JS/TS count differs from the 0.1.8 run (300 of 614 `.ts` files). ripgrep gives 78 of 105 `.rs` files on both `b1a9eb1d` and `f48a51e`.

## Speed: wall seconds, median, 0.2.1 (`b1a9eb1d`) and 0.2.2 (`f48a51e`)

Peak MB is the larger sample. `exit` is the same on both shas in every row (`diff` and `merge-check` exit 1 when they find changes).

| language / repo | command | state | n | 0.2.1 s | 0.2.2 s | change | peak MB 0.2.1 / 0.2.2 |
|---|---|---|---|---|---|---|---|
| polyglot sample | map | cold | 3 | 0.66 | 0.65 | -2% | 106 / 104 |
| polyglot sample | map | warm_same | 3 | 0.4 | 0.39 | -3% | 103 / 104 |
| polyglot sample | tests | cold | 3 | 0.2 | 0.41 | +105% | 26 / 29 |
| polyglot sample | tests | warm_same | 3 | 0.17 | 0.18 | +6% | 26 / 28 |
| polyglot sample | diff | cold | 3 | 0.43 | 0.64 | +49% | 28 / 29 |
| polyglot sample | diff | warm_same | 3 | 0.17 | 0.18 | +6% | 27 / 28 |
| polyglot sample | forest | cold | 3 | 0.39 | 0.6 | +54% | 27 / 28 |
| polyglot sample | forest | warm_same | 3 | 0.17 | 0.17 | +0% | 27 / 27 |
| polyglot sample | preload | cold | 3 | 0.39 | 0.77 | +97% | 27 / 29 |
| polyglot sample | preload | warm_same | 3 | 0.15 | 0.16 | +7% | 26 / 27 |
| Python django | map | cold | 1 | 7.2 | 4.7 | -35% | 338 / 350 |
| Python django | map | warm_same | 1 | 2.12 | 1.79 | -16% | 238 / 251 |
| Python django | tests | cold | 1 | 21.16 | 81.91 | +287% | 298 / 350 |
| Python django | tests | warm_same | 1 | 20.78 | 64.31 | +209% | 277 / 337 |
| Python django | diff | cold | 1 | 1.01 | 0.94 | -7% | 80 / 81 |
| Python django | diff | warm_same | 1 | 0.48 | 0.5 | +4% | 77 / 78 |
| Python django | forest | cold | 1 | 6.4 | 3.63 | -43% | 133 / 135 |
| Python django | forest | warm_same | 1 | 1.71 | 1.63 | -5% | 120 / 123 |
| Python django | preload | cold | 1 | 46.07 | 36.0 | -22% | 116 / 142 |
| Python django | preload | warm_same | 1 | 0.65 | 0.63 | -3% | 98 / 101 |
| JS/TS vite | map | cold | 2 | 1.76 | 1.6 | -9% | 207 / 228 |
| JS/TS vite | map | warm_same | 2 | 0.87 | 0.79 | -9% | 138 / 156 |
| JS/TS vite | tests | cold | 2 | 1.51 | 0.97 | -36% | 78 / 48 |
| JS/TS vite | tests | warm_same | 2 | 0.48 | 0.68 | +42% | 35 / 47 |
| JS/TS vite | diff | cold | 2 | 0.76 | 0.77 | +1% | 40 / 41 |
| JS/TS vite | diff | warm_same | 2 | 0.43 | 0.43 | +0% | 40 / 40 |
| JS/TS vite | forest | cold | 2 | 2.11 | 1.37 | -35% | 70 / 67 |
| JS/TS vite | forest | warm_same | 2 | 0.61 | 0.64 | +5% | 61 / 61 |
| JS/TS vite | preload | cold | 2 | 7.98 | 5.89 | -26% | 53 / 125 |
| JS/TS vite | preload | warm_same | 2 | 0.26 | 0.27 | +4% | 42 / 43 |
| Go cli | map | cold | 3 | 2.37 | 2.21 | -7% | 309 / 320 |
| Go cli | map | warm_same | 3 | 0.82 | 0.79 | -4% | 145 / 156 |
| Go cli | tests | cold | 3 | 3.55 | 1.06 | -70% | 170 / 49 |
| Go cli | tests | warm_same | 3 | 0.56 | 0.57 | +2% | 46 / 49 |
| Go cli | diff | cold | 3 | 0.37 | 0.36 | -3% | 50 / 50 |
| Go cli | diff | warm_same | 3 | 0.25 | 0.26 | +4% | 49 / 50 |
| Go cli | forest | cold | 3 | 4.51 | 1.86 | -59% | 77 / 77 |
| Go cli | forest | warm_same | 3 | 0.64 | 0.61 | -5% | 76 / 77 |
| Go cli | preload | cold | 3 | 15.45 | 9.73 | -37% | 72 / 206 |
| Go cli | preload | warm_same | 3 | 0.44 | 0.38 | -14% | 56 / 58 |
| Java guava | map | cold | 1 | 9.78 | 8.25 | -16% | 550 / 613 |
| Java guava | map | warm_same | 1 | 5.71 | 1.34 | -77% | 408 / 235 |
| Java guava | tests | cold | 1 | 15.03 | 12.61 | -16% | 277 / 282 |
| Java guava | tests | warm_same | 1 | 5.71 | 1.29 | -77% | 281 / 83 |
| Java guava | diff | cold | 1 | 18.4 | 4.95 | -73% | 80 / 81 |
| Java guava | diff | warm_same | 1 | 0.66 | 0.62 | -6% | 77 / 78 |
| Java guava | forest | cold | 1 | 19.86 | 23.29 | +17% | 105 / 107 |
| Java guava | forest | warm_same | 1 | 7.99 | 1.25 | -84% | 91 / 93 |
| Java guava | preload | cold | 1 | 32.14 | 8.7 | -73% | 89 / 406 |
| Java guava | preload | warm_same | 1 | 0.47 | 0.47 | +0% | 86 / 87 |
| C# Newtonsoft.Json | map | cold | 2 | 2.13 | 1.94 | -9% | 238 / 243 |
| C# Newtonsoft.Json | map | warm_same | 2 | 2.76 | 0.68 | -75% | 213 / 141 |
| C# Newtonsoft.Json | tests | cold | 2 | 2.88 | 2.0 | -31% | 125 / 128 |
| C# Newtonsoft.Json | tests | warm_same | 2 | 2.68 | 0.53 | -80% | 126 / 50 |
| C# Newtonsoft.Json | diff | cold | 2 | 7.75 | 3.44 | -56% | 52 / 54 |
| C# Newtonsoft.Json | diff | warm_same | 2 | 0.32 | 0.37 | +16% | 44 / 45 |
| C# Newtonsoft.Json | forest | cold | 2 | 7.13 | 2.69 | -62% | 68 / 67 |
| C# Newtonsoft.Json | forest | warm_same | 2 | 2.46 | 0.49 | -80% | 58 / 59 |
| C# Newtonsoft.Json | preload | cold | 2 | 9.41 | 3.34 | -65% | 60 / 151 |
| C# Newtonsoft.Json | preload | warm_same | 2 | 0.27 | 0.25 | -7% | 46 / 47 |
| C# serilog | map | cold | 3 | 0.82 | 0.81 | -1% | 123 / 122 |
| C# serilog | map | warm_same | 3 | 0.74 | 0.46 | -38% | 120 / 110 |
| C# serilog | tests | cold | 3 | 0.52 | 0.44 | -15% | 39 / 41 |
| C# serilog | tests | warm_same | 3 | 0.48 | 0.23 | -52% | 39 / 31 |
| C# serilog | diff | cold | 3 | 1.19 | 0.87 | -27% | 31 / 31 |
| C# serilog | diff | warm_same | 3 | 0.19 | 0.19 | +0% | 28 / 29 |
| C# serilog | forest | cold | 3 | 1.25 | 0.93 | -26% | 32 / 32 |
| C# serilog | forest | warm_same | 3 | 0.47 | 0.21 | -55% | 31 / 30 |
| C# serilog | preload | cold | 3 | 1.73 | 1.22 | -29% | 32 / 46 |
| C# serilog | preload | warm_same | 3 | 0.16 | 0.17 | +6% | 29 / 29 |
| Kotlin okhttp | map | cold | 2 | 1.75 | 1.55 | -11% | 189 / 197 |
| Kotlin okhttp | map | warm_same | 2 | 1.95 | 0.63 | -68% | 175 / 134 |
| Kotlin okhttp | tests | cold | 2 | 1.74 | 1.25 | -28% | 87 / 90 |
| Kotlin okhttp | tests | warm_same | 2 | 1.69 | 0.42 | -75% | 87 / 45 |
| Kotlin okhttp | diff | cold | 2 | 0.2 | 0.21 | +5% | 36 / 36 |
| Kotlin okhttp | diff | warm_same | 2 | 0.2 | 0.21 | +5% | 36 / 36 |
| Kotlin okhttp | forest | cold | 2 | 4.58 | 2.07 | -55% | 50 / 50 |
| Kotlin okhttp | forest | warm_same | 2 | 1.75 | 0.45 | -74% | 46 / 47 |
| Kotlin okhttp | preload | cold | 2 | 7.24 | 3.36 | -54% | 46 / 103 |
| Kotlin okhttp | preload | warm_same | 2 | 0.23 | 0.24 | +4% | 41 / 41 |
| PHP laravel-framework | map | cold | 1 | 7.58 | 7.07 | -7% | 482 / 521 |
| PHP laravel-framework | map | warm_same | 1 | 8.83 | 1.52 | -83% | 406 / 244 |
| PHP laravel-framework | tests | cold | 1 | 9.99 | 9.19 | -8% | 294 / 299 |
| PHP laravel-framework | tests | warm_same | 1 | 8.13 | 1.18 | -85% | 268 / 86 |
| PHP laravel-framework | diff | cold | 1 | 30.47 | 15.09 | -50% | 84 / 76 |
| PHP laravel-framework | diff | warm_same | 1 | 0.4 | 0.37 | -8% | 69 / 69 |
| PHP laravel-framework | forest | cold | 1 | 32.04 | 16.18 | -50% | 117 / 117 |
| PHP laravel-framework | forest | warm_same | 1 | 12.9 | 1.25 | -90% | 97 / 100 |
| PHP laravel-framework | preload | cold | 1 | 43.99 | 22.59 | -49% | 102 / 325 |
| PHP laravel-framework | preload | warm_same | 1 | 0.59 | 0.55 | -7% | 89 / 91 |
| Ruby rubocop | map | cold | 2 | 3.71 | 3.68 | -1% | 305 / 312 |
| Ruby rubocop | map | warm_same | 2 | 4.71 | 0.78 | -83% | 282 / 153 |
| Ruby rubocop | tests | cold | 2 | 4.78 | 5.1 | +7% | 193 / 198 |
| Ruby rubocop | tests | warm_same | 2 | 4.63 | 0.79 | -83% | 193 / 63 |
| Ruby rubocop | diff | cold | 2 | 15.79 | 6.84 | -57% | 56 / 57 |
| Ruby rubocop | diff | warm_same | 2 | 0.4 | 0.37 | -8% | 55 / 56 |
| Ruby rubocop | forest | cold | 2 | 10.35 | 6.89 | -33% | 65 / 66 |
| Ruby rubocop | forest | warm_same | 2 | 5.09 | 0.62 | -88% | 63 / 63 |
| Ruby rubocop | preload | cold | 2 | 14.33 | 7.86 | -45% | 57 / 194 |
| Ruby rubocop | preload | warm_same | 2 | 0.3 | 0.27 | -10% | 56 / 56 |
| Rust ripgrep | map | cold | 3 | 1.28 | 1.25 | -2% | 136 / 138 |
| Rust ripgrep | map | warm_same | 3 | 1.11 | 0.88 | -21% | 133 / 136 |
| Rust ripgrep | tests | cold | 3 | 1.46 | 1.25 | -14% | 58 / 60 |
| Rust ripgrep | tests | warm_same | 3 | 1.17 | 0.95 | -19% | 57 / 60 |
| Rust ripgrep | diff | cold | 3 | 0.66 | 0.61 | -8% | 37 / 37 |
| Rust ripgrep | diff | warm_same | 3 | 0.27 | 0.27 | +0% | 36 / 36 |
| Rust ripgrep | forest | cold | 3 | 2.3 | 1.49 | -35% | 40 / 41 |
| Rust ripgrep | forest | warm_same | 3 | 1.3 | 0.86 | -34% | 38 / 39 |
| Rust ripgrep | preload | cold | 3 | 2.84 | 1.69 | -40% | 39 / 67 |
| Rust ripgrep | preload | warm_same | 3 | 0.18 | 0.18 | +0% | 31 / 31 |
| Swift Alamofire | map | cold | 2 | 1.18 | 1.17 | -1% | 152 / 153 |
| Swift Alamofire | map | warm_same | 2 | 1.11 | 0.85 | -23% | 141 / 143 |
| Swift Alamofire | tests | cold | 2 | 1.16 | 0.88 | -24% | 55 / 58 |
| Swift Alamofire | tests | warm_same | 2 | 1.04 | 0.82 | -21% | 53 / 55 |
| Swift Alamofire | diff | cold | 2 | 0.47 | 0.44 | -6% | 33 / 32 |
| Swift Alamofire | diff | warm_same | 2 | 0.2 | 0.21 | +5% | 31 / 32 |
| Swift Alamofire | forest | cold | 2 | 1.83 | 1.21 | -34% | 50 / 51 |
| Swift Alamofire | forest | warm_same | 2 | 0.84 | 0.64 | -24% | 50 / 51 |
| Swift Alamofire | preload | cold | 2 | 3.04 | 1.88 | -38% | 35 / 79 |
| Swift Alamofire | preload | warm_same | 2 | 0.17 | 0.22 | +29% | 32 / 32 |
| shell nvm | map | cold | 3 | 0.77 | 0.76 | -1% | 114 / 115 |
| shell nvm | map | warm_same | 3 | 0.46 | 0.45 | -2% | 108 / 109 |
| shell nvm | tests | cold | 3 | 0.34 | 0.33 | -3% | 40 / 43 |
| shell nvm | tests | warm_same | 3 | 0.19 | 0.21 | +11% | 27 / 30 |
| shell nvm | diff | cold | 3 | 0.66 | 0.59 | -11% | 39 / 40 |
| shell nvm | diff | warm_same | 3 | 0.21 | 0.21 | +0% | 30 / 30 |
| shell nvm | forest | cold | 3 | 0.53 | 0.49 | -8% | 41 / 41 |
| shell nvm | forest | warm_same | 3 | 0.2 | 0.2 | +0% | 30 / 31 |
| shell nvm | preload | cold | 3 | 0.69 | 0.77 | +12% | 38 / 44 |
| shell nvm | preload | warm_same | 3 | 0.16 | 0.17 | +6% | 27 / 28 |
| C redis | map | cold | 1 | 3.18 | 2.61 | -18% | 374 / 385 |
| C redis | map | warm_same | 1 | 0.86 | 0.85 | -1% | 152 / 162 |
| C redis | tests | cold | 1 | 4.71 | 1.46 | -69% | 255 / 80 |
| C redis | tests | warm_same | 1 | 0.77 | 0.8 | +4% | 57 / 59 |
| C redis | diff | cold | 1 | 7.34 | 3.33 | -55% | 86 / 87 |
| C redis | diff | warm_same | 1 | 0.58 | 0.57 | -2% | 68 / 68 |
| C redis | forest | cold | 1 | 5.85 | 2.21 | -62% | 93 / 88 |
| C redis | forest | warm_same | 1 | 0.65 | 0.61 | -6% | 79 / 80 |
| C redis | preload | cold | 1 | 9.32 | 3.19 | -66% | 80 / 281 |
| C redis | preload | warm_same | 1 | 0.31 | 0.32 | +3% | 68 / 68 |

## Regressions against 0.2.1

All of these are measured above; none is a miss in test selection (0 misses on 0.2.1 and 0.2.2).

1. **`rco tests` on django is about 4 times slower.** Cold `rco tests HEAD~3 HEAD`: 21.16 s on `b1a9eb1d` and 81.91 s on `f48a51e` (1 run each in the speed table); warm_same 20.78 s and 64.31 s. A repeat, 2 runs each from an empty facts database, follows (seconds, output bytes; `--cautious` is also slower than 0.2.1). The 0.2.2 direct set also selects fewer files: 261 of 641 test files, against 620 on 0.2.1 and 620 with `--cautious` (the last three lines give select, test files selected, test files in the suite and node ids).

```
v021 run1 exit=0 secs=18.7 bytes=409622
v021 run2 exit=0 secs=21.9 bytes=409622
v022 run1 exit=0 secs=83.4 bytes=481405
v022 run2 exit=0 secs=85.2 bytes=481405
v022cautious run1 exit=0 secs=66.7 bytes=491086
v022cautious run2 exit=0 secs=67.6 bytes=491086
v021-1 tests 620 641 nodes 942
v022-1 tests 261 641 nodes 1215
v022cautious-1 tests 620 641 nodes 1333
FINISHED
```

   Other repos got faster on the same command (cli cold 3.55 s to 1.06 s, redis 4.71 s to 1.46 s, guava 15.03 s to 12.61 s), so the cost is specific to a large Python test suite, where `rco tests` now builds test-function ids.
2. **Map savings: the with-rco side is a little bigger on every repo**, so total saved drops by 0.0 to 1.3 points (laravel-framework 21.1% to 19.8%, okhttp 29.3% to 28.3%, Alamofire 37.6% to 37.0%). serilog loses one more commit (8/0/2 to 7/0/3). The cause is a fixed per-map addition (extractor versions and the C# `vis` attribute), measured on serilog at `6c3fbcf6`: 15,540 to 15,898 characters.
3. **Small-repo cold start is slower.** On the polyglot sample (about 70 files, 3 runs, cold): `tests` 0.20 s to 0.41 s, `diff` 0.43 s to 0.64 s, `forest` 0.39 s to 0.60 s, `map --preload` 0.39 s to 0.77 s. Warm runs are the same. On every real repo of 100 files or more cold runs are equal or faster (ripgrep, 105 `.rs` files: `forest` 2.30 s to 1.49 s, `preload` 2.84 s to 1.69 s).
4. **Peak memory on cold `map --preload` is higher** (ripgrep 39 MB to 67 MB, cli 72 MB to 206 MB, guava 89 MB to 406 MB, redis 80 MB to 281 MB), because work moved to the worker pool. Warm peaks are equal or lower; `tests` cold peak is lower on cli (170 MB to 49 MB), redis (255 MB to 80 MB) and vite (78 MB to 48 MB).
5. **Noise, not regressions** (n of 1 or 2, under 0.2 s or no repeat): vite `tests` warm_same 0.48 s to 0.68 s (n=2), guava `forest` cold 19.86 s to 23.29 s (n=1, while warm_same went 7.99 s to 1.25 s).

Not a regression but worth reading: C (redis) saves 54.4% in total and loses on 8 of 10 commits (median -37.0%) on both shas; Go (cli) wins 4 of 10 with a 0.2% median.

## Cells that changed in the README

Every other grid cell matched its measurement and is unchanged.

- Languages table, "Measured savings" column: Python, JS/TS, Go, Java, C#, Kotlin, PHP, Ruby, Swift and shell now carry the `f48a51e` replay (the older figures stay, labelled not comparable); C and C++ gains redis. Rust: 78 of 105 files have an edge (the table said 77).
- The `--passed` paragraph: Python, Go, JS/TS and Rust narrow to test functions (it said only Python).
- Grid, `rco tests`: JS/TS, Go, Java and Rust narrow to test functions.
- Grid, node kinds: Go adds `alias`, `impl`, `type`; Rust adds `type`, `impl`, `command`, `flag`, `route`; Java, JS/TS and Kotlin add `command`, `flag`, `route`; Terraform adds `run`; GraphQL lists `input`, `interface`, `union`, `enum` and its `field` nodes.
- Grid, `sig`: GraphQL now has it (5 of 13 fixture nodes); COBOL has it on the program node only (1 of 4).
- Grid, `diff` callers and `merge-check` uses: PHP measured (2 callers; `php/Use.php:open`); CSS callers corrected (an added rule lists its own line); shell uses stay not measured because the two-branch run changes no shell function.
- Grid heading and the fingerprint paragraph: sha and date updated; per-language fingerprint savings stay not measured.

## Not measured, and why

| item | reason |
|---|---|
| Replay savings for CSS, SQL, PowerShell, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue, Svelte, Astro | no pinned repository for them on the box; the older figures stay with their own sha |
| Test selection hits and misses for shell, PowerShell, CSS, SQL | no selection fixture (sample answers `none` or `all`) |
| Test selection on real repositories (fmt, element-plus, skeleton, terraform-aws-vpc) | clones not on the box |
| Fixture `failed` lists | committed lists used, not re-measured: needs each toolchain, and dotnet, swift, terraform, protoc and kotlinc are not installed |
| `rco verify` per language | the command reads captured outputs, not a language; measured on the sample for `--schema`, `--openapi`, `--help-text` |
| `merge-check` uses for shell | the two-branch run changed no shell function |
| Fingerprint savings per language | only this repository has a `[[tests.fingerprint]]` entry |
| `lines` on languages other than Python and `.pyi` | measured: always absent (0 nodes on every fixture and real repo) |
| `rco suspects` | outside the per-language grid; measured in its own README section |
| Speed per language for CSS, SQL, PowerShell, Docker, Protocol Buffers, GraphQL, `.pyi`, Terraform, COBOL, Vue, Svelte, Astro | no pinned repository; the polyglot sample is one repository, so it gives one row for all of them |
| `merge-check` speed | skipped in this pass; `docs/baseline/perf-022.md` has it for 8 repos |
