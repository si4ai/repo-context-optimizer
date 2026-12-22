# Commands

rco has thirteen commands: `rco map`, `rco tree`, `rco forest`, `rco diff`, `rco tests`, `rco touch`, `rco merge-check`, `rco suspects`, `rco baseline`, `rco verify`, `rco fingerprint`, `rco init` and `rco mcp`. Every command prints JSON by default (card 1394); `--format markdown` renders the same object. Parse the JSON for one field; use Markdown when a cold agent needs the whole report, because it is smaller (no repeated keys, quotes or escaping). Every command also takes `--repo PATH` (default `.`), `--format json|markdown` and `--out FILE`. The [output contract](design/output-contract.md#output-contract) applies to every command. Defaults match the [quick start](design/zero-config.md#just-works).

Removed in 0.1.9, each now a usage error: `pack` (now `map`), `update` (now `map --preload`), `replay` (now `baseline`), `affected` (now `tests`), `live` (now `verify`), `triage`, `notice` and `plan` (now `merge-check`), and `pin`, `drift`, `check`, `contract` and `metrics` (deleted; `diff` compares the contract of two commits).

`rco map`, `rco tests` and `rco merge-check` each print one measured record line on stderr, always, including when `.rco/` exists. The line starts with `rco:` so it can be pasted into a PR body. Token counts use the same estimator as `used` (tiktoken `o200k_base`, or characters / 3.5) and print as an integer below 1000, or as thousands with at most one decimal (`4.1k`, `38k`):

    rco: map 4.1k tok vs 38k (12 files)
    rco: tests 14/212
    rco: tests run_all 212/212 (.github/workflows/ci.yml: test config or infra, so every test may see it)
    rco: merge-check 0 overlaps

`rco map` compares estimated tokens of `parts` (what an agent looks up) against the tokens of the `--for` files; without `--for` the line is `map 0 tok vs 0 (0 files)`. `rco tests` prints selected/total test files at HEAD; on `run_all` it prints the suite size and the first reason, not the graph selection, and the JSON includes `all_tests`. `rco merge-check` prints the number of distinct paths in the report's `overlap` lists (default and `--order`). A stacked pair with an empty overlap list counts as 0.

## `rco map [SHA] [--for FILES] [--list [KIND|PATH] | --search REGEX | --get NAME] [--preload] [--clear] [--name NAME]`

- Output is JSON (schema `rco.agentmap/2`), like every command's (card 1394), except `rco map --for FILE...`, which prints Markdown by default because an agent reads it whole; `--format json` asks for the JSON, and `--format markdown` or `--format md` asks for Markdown. `--format markdown` renders the same object, and is the smaller choice when a cold agent needs the whole map.
- The map's keys are short but readable, and nothing is lost against the stored Tree (`rco.tree/1`, which `rco tree` prints and which TreeHash is computed from, unchanged): a node's `lines` is `[begin, end]` (either may be null) where the Tree has `line_begin` and `line_end`; a node leaves out `module` when it equals its parent's (a top node's parent is its tree), so read an absent `module` as the parent's and an empty one as none; a tree's `hash` is its ModuleHash (`module_hash` in the stored Tree) and a `forest` entry's `hash` is its TreeHash (`tree_hash` in `rco forest`, and in its `prose`); `extractors` is written once on the map, and a tree keeps its own only when it differs. Every other key (`kind`, `name`, `path`, `sig`, `doc`, `attrs`, `children`, `derived_doc`) is as before.
- `SHA` defaults to `HEAD`. A repository with no commits still yields an empty map and exit 0.
- `--for` is optional. If omitted, the map is the whole-repo Forest plus every Tree at the commit as stored (`trees`, the same Tree JSON `rco map --preload` stores and `rco tree` prints). If present, the map is the Forest entries of the modules that own those paths and of the modules of the files they import, and the signatures of the symbols the `--for` files name in the files they import (one hop in the file import graph, across module boundaries); an imported file none of whose symbols is named keeps its whole outline. Before 0.3.3 the Forest held every one-hop module of the owner and each imported file was outlined whole. The `--for` files' own nodes are in `parts`, not in `trees` (see below). Imported files are ranked nearest first (imported by more `--for` files, then nearer by directory, then by path). A `--for` path that matches no module is a warning on stderr; the command still exits 0.
- When the `--for` files import no other file in the repo and have no call sites, the map is one note, `nothing to add for these files: they import no other file in the repo; look up their parts`, plus `parts`, and exits 0.
- There is no size cap and nothing is cut. `used` is the estimated tokens of the JSON the command emits (tiktoken `o200k_base` when the `tokens` extra is installed, otherwise characters / 3.5, rounded up), measured from that JSON. The stderr record line compares tokens of `parts` against the `--for` files, not `used`.
- `built` says where the map came from: `source` (`store`, `git` or `worktree`), `head`, `behind` (commits behind HEAD, or null when not on HEAD's history) and `differs` (working-tree paths that differ; with `--for`, only paths in the owning modules). With `source` `worktree`, those edits are already in the map. The command still exits 0.
- `parts` (card 1390) has one entry per `--for` file: `path`, `base`, `nodes` (the file's nodes as in its Tree: signatures, docs and children, never the body), `changed` and `removed`. With a base (HEAD for a working-tree map; `rco baseline` passes the commit's parent), `changed` lists the nodes that are new or whose object (kind, name, sig, doc, attrs) differs from base, and `removed` the ones that are gone, each as its names from the file's top node down (`["pkg.a", "Job", "run"]`). With no base (a clean map), `base` and `changed` are null and the part is the outline. A body-only edit changes no node, since nodes carry no body or line range yet. The agent looks parts up instead of reading the file top to bottom, and opens the file only to edit there.
- `--list`, `--search` and `--get` look nodes up in that same map and print a JSON list (card 1391). Each item is a node object as it is in the map's Trees (`kind`, `name`, `path`, `sig`, `doc`, `attrs`, `lines`, `module`, `children`), with its `module` filled in when the map left it out, found by walking `trees[].nodes[]`, then `parts[].nodes[]`, and their `children` depth first. `--list` returns every node; `--list KIND` (a kind some node has, such as `function`, `method`, `class`, `flag`) or `--list PATH` (a file or directory; a child node belongs to its parent's file) filters it. `--search REGEX` returns the nodes whose name matches (Python `re.search`); `--get NAME` returns the nodes with exactly that name, always as a list, since names collide (`run`, `to_obj`, `--repo`). Use one of the three at a time; they combine with `--for` and `SHA`. Child nodes carry no `path` of their own, and a result that has no `module` of its own gets its parent's. With no rco code, [`map-lookup.py`](guide/examples/map-lookup.py), [`map-lookup.ps1`](guide/examples/map-lookup.ps1) and [`map-lookup.sh`](guide/examples/map-lookup.sh) (jq) do the same three on the JSON.
- `--docs` (card 1488) adds `docs` to every node that a README, a Markdown file under a `docs/` directory, or a Python docstring names as code (in backticks or a fenced block): a list of `{path, start, end}` pointers, with `path` from the git work-tree root (the same from any subdirectory) and 1-based inclusive lines of the span that names it (the fenced block, table row, list item, heading or paragraph). Touching spans of one file are joined. Links are by exact name, no model: flags and commands match with dashes, underscores and case dropped (`--dry-run`, `dry_run`, `dryRun`), and a flag only under the command its line or heading names (`rco map --for` never links to `rco tree --for`); class, function and method names match as written, and a bare word that is not snake_case or camelCase (`load`, `Module`) or that names more than 3 nodes links to none. Contracts under test and fixture directories link only to docs in the same top directory. Without `--docs` or `--doc-text` the output is byte for byte the same as before. JSON is for a precise lookup.
- `--doc-text` is for a cold agent: it implies `--docs` and prints Markdown: the nodes (one line each, with their `path:start-end` pointers, for `--list`, `--search` and `--get`; the map's own Markdown otherwise), then `## Docs` with every linked span once, verbatim, under a `#### path:start-end` heading.
- `--doc-refs` (card 1488) prints a report instead of the map (schema `rco.docrefs/1`): `dead`, Markdown mentions of a flag or a subcommand that the command named on the same line or heading does not have (`tool run --force` when `tool run` has no `--force`; `tool purge` when `tool` has subcommands and none is `purge`; `--help` and `--version` are never dead); `undocumented`, the commands and flags outside test and fixture directories that no doc names; and `coverage`: per language, public contracts (commands, flags, routes, classes, functions, methods outside test and fixture directories, no `_` name) and how many have an exact doc link, and doc sections (heading to heading) and how many hold a link.
- `--doc-sync` (card 1611) prints a bidirectional docs <-> code consistency report across both trees and forest (schema `rco.docsync/1`), compact Markdown by default (`--format json` for JSON). `docs_to_code` reports dead CLI subcommand/flag mentions (including flags after positional args) in `trees`, dead qualified Python symbol references (`pkg.mod.Sym`, `module.func()`, `ClassName.method`) in `symbols`, and dead repo paths or dotted module references in `forest`. `code_to_docs` reports undocumented public commands, flags, routes, exports, and unlinked code modules in trees, plus undocumented code forest modules and entrypoints, each paired with a `suggested_doc` hint from `doclinks` or nearest docs. Pass `--diff [BASE]` to scope findings to drift introduced or touched since `BASE` (default: merge-base with the default branch, or `HEAD~1`), `--strict` to exit 1 when actionable findings exist, and `--ignore GLOB` (repeatable) or `[docs] ignore = [...]` in `rco.toml` to skip doc or code paths.
- Known limit: the check runs when the map is built. A map saved to a file and read later still shows the commit and the HEAD it was built at; compare those with the current HEAD yourself.

The map is looked up; raw files are fetched on demand.

Which command reads and writes what:

```mermaid
flowchart LR
    G[git history] --> MP[rco map]
    MP -->|Trees, Forest, filled on read| ST[(cache in .rco/)]
    PL[rco map --preload] -->|Trees, Forest, pointer| ST
    ST --> MP
    G --> DF[rco diff]
    DF -->|contract changes| MC[rco merge-check]
    B[open branches] --> MC
    MP --> A[agent]
    MC -->|conflicts, affected branches| A
```

### The cache: lazy fill, `--preload` and `--clear` (card 1403)

- Plain `rco map` fills the cache as it reads: when the store lacks a commit's Trees, it builds them from git, saves the missing ones (content-addressed, so a rerun writes nothing new) and indexes the commit. It never moves a pointer.
- `--preload [--name NAME]` does the same work ahead of time for `SHA` (default `HEAD`), moves the named pointer (default `main`) to it and drains the queue of mined prose. It replaces the old update command. Twice is the same as once. By default it prints a short Markdown summary with the pointer, the old and new commit, whether the pointer moved, and the counts of extracted and queued modules, so a cold preload on a large repo stays small. `--format json` prints the full `rco.update/1` report, with the `extracted` and `queued` module lists. The post-merge hook from `rco init --hooks` and the CI job from `rco init` run it.
- `--clear [--name NAME]` empties this repo's cache: Trees, prose and the named pointer, or every pointer without `--name`. It never touches git or source files. The next `rco map` refills lazily, `--preload` actively. `--clear --preload` clears, then preloads.

## `rco tree [SHA] [--for PATHS]`

`SHA` defaults to `HEAD`. Prints the Map (the Trees) of that commit. `--for` limits the Map to the modules that own those paths; a path that matches no module is a warning on stderr, and the command still exits 0. A repository with no commits yields an empty Map (`modules=0`) and exit 0.

## `rco forest [SHA]`

`SHA` defaults to `HEAD`. Prints the computed Forest of that commit. A repository with no commits yields an empty Forest and exit 0.

## `rco diff [BASE] [HEAD]`

`BASE` defaults to the merge-base of the repository's default branch and `HEAD`. `HEAD` defaults to `HEAD`.

Lists added, removed, and changed signatures, flags, columns, and routes. For each changed class, function, method, field, or constant, it lists callers as `file:line`. A caller counts only when it resolves to that symbol. In Python, that means through imports, `self`, an annotation, an assignment from a constructor or from a function whose declared return type is the class, or a constructor keyword. An attribute on a receiver rco cannot resolve is not counted, so in Python rco can miss a caller but never invents one. In JS/TS, Go, Rust, shell, and PowerShell, a top-level name counts as a whole-word use in the defining file or in a file that imports it (for Go, also the same package), and a member counts as `.name` (or `::name` in Rust) on any receiver in those files; that can invent a caller, for example `cfg.timeout` in a file that imports a class with a `timeout` field.

The markdown report lists changes in test files (test functions, fixtures, test constants) in their own `Test symbols` section after the others, with their count in the headline, so a reader finds the contracts first. The JSON and the exit code do not change. `rco diff` does not read inside function bodies or settings values and lists public contracts only (a private method, such as a Ruby method under `private` or a Python `_name`, is not a contract; card 1538), so a code file that changed with no contract change is named in one line, which says to read `git diff` for it (`body_only` in the JSON, ten names at most in the markdown, test files left out); a body-only change alone does not set exit 1. A Java file's package-private top-level types are not contracts, but the file's `hidden_types` attribute names them, so a removed or added `.java` file says which types it held (card 1563). Exit 1 means contract changes were found, not an error: the report is complete, and stderr says so (card 1539). Exit 0 means no contract change.

`rco diff --staged [BASE]` diffs the index and `rco diff --worktree [BASE]` diffs the working tree (tracked changes plus untracked files that are not ignored). With either flag, `BASE` defaults to `HEAD`. rco still reads only git objects. It first writes the index or working tree as a commit object with fixed author, committer, and dates, so the same content always gives the same SHA. Only loose objects are written: no ref moves, and the real index is never touched.

- `--stale-docs` (card 1488) adds `stale_docs`: for each removed or changed command, flag, route, class, function or method, the doc spans at HEAD that name it (the same exact-name links as `rco map --docs`, plus a bare name inside a fenced block in a programming language such as `js` or `ts`, which `--docs` does not link (card 1553), with a flag linked only under a command its line or heading names) and that the diff did not touch (no line added inside the span). Each entry is `op`, `key`, `kind`, `path` and `docs: [{path, start, end}]`, paths from the work-tree root. Without the flag the output is byte for byte the same as before.
- `--doc-text` implies `--stale-docs` and prints Markdown: the diff, the untouched spans per contract, then each span once, verbatim.

## `rco tests [BASE] [HEAD] [--staged | --worktree] [--ignore GLOB] [--list] [--os linux|windows|macos] [--explain]`

Renamed from `affected` (card 1400); flags and behavior are the same, and the `rco.toml` section follows the new name.

Selects tests from a diff. A test is picked when it changed itself or reaches a changed file through in-repo imports in any supported language. Imports are read at both `BASE` and `HEAD`, so a test that imported a deleted file is still picked. Python imports also resolve from the importing file's own directory, as pytest sees them. A changed nested `conftest.py` picks every test under its directory.

A changed file is also picked up by path: any code file whose text names its file name (a test that runs `ci/report.sh` or opens `data/cases.json`) counts as a reader, and the tests that are or import that reader are picked. This is a text match on the file name, so it can pick too many tests, never too few, for files named in full.

Docs (`*.md`, `*.rst`, `*.adoc`, `LICENSE` and the like, anything under `docs/` or `doc/`) that no code file names pick nothing, so a docs-only change needs no tests. Files under a test directory (`tests/`, `fixtures/`, `testdata/`, ...) are never docs. Test config and infra (`pyproject.toml`, `setup.cfg`, `setup.py`, `tox.ini`, `pytest.ini`, a top-level `conftest.py`, requirements and lock files, `package.json`, `go.mod`, `Cargo.toml`, `Makefile`, `rco.toml`, `.github/workflows/`, and each language's build files such as `*.csproj`, `*.sln`, `*.props`, `build.gradle(.kts)`, `settings.gradle(.kts)`, `pom.xml`, `composer.json`, even when a code file names one) sets `run_all`. An infra file under `fixtures/`, `testdata/`, `test_data/`, `golden/` or `__tests__/` is test data; one under `test/` or `tests/` is not. Any other file that is not code and that no code file names sets `run_all` too. Each reason is listed. `--ignore GLOB` drops paths that you know no test reads. `--staged` and `--worktree` work as in `rco diff`.

For CI, `--format json` gives `select`: `all` (run every test), `tests` (run the `tests` list) or `none` (skip the test job), plus `all_tests` (every test file at HEAD), `by_path` (each changed file and the code files that name it in code, not in a comment, a docstring or a fixture tree they write), `scans` (each changed file and the Python files that walk or glob its directory, such as a test that checks every module under `src/`) and `docs` (changed docs that picked nothing). The JSON report also has `nodes`, the pytest node IDs (`path::test_fn`, `path::Class::test_fn`) whose code reaches a changed function, class, import or module-level name, and `whole`, each test file that runs whole and why (card 1410); a changed test class body (a class attribute) selects that class's node, a changed module-level `pytestmark` runs its file whole (card 1421), and a selected test file no node reached still runs whole. `why` gives each selected test file and node ID the reason it was picked: the import chain to the changed file, or the changed names a test uses (card 1414). In Go, a change reaches every file of its package directory, test files included. `--list` prints those node IDs and whole files, one per line, and every test file when `run_all` is set. With `select` of `none` the list is empty, and `pytest $(rco tests --list)` then runs everything, which is safe; to skip, read `select`. Imports computed at run time, and files opened by a computed name or a glob of a directory rco cannot resolve from `__file__`, `Path()` or `os.path`, are not seen. Test files are `test_*.py`, `*_test.py`, `*_test.go`, `*.test.*`, `*.spec.*`, anything under `__tests__/`, `.rs` files directly in a `tests/` directory, Java `*Test.java`, `*Tests.java`, `*IT.java`, `*TestCase.java`, `Test*.java` and `.java` files under `test/` or `tests/`, C# `*Test.cs`, `*Tests.cs`, `*TestCase.cs`, `*Fixture.cs` and `.cs` files under `test/`, `tests/` or a `*.Tests` project directory, Kotlin `*Test.kt`, `*Tests.kt`, `*IT.kt`, `*TestCase.kt`, `*Spec.kt` and `.kt` files under `test/`, `tests/` or a `*Test` source set such as `jvmTest/`, and PHP `*Test.php`, `*Tests.php`, `*TestCase.php` and `.php` files under `tests/` or `test/`. Always exits 0.

Never rerun tests on code that already passed (`--record`, `--passed`): `rco tests --record [HEAD]` prints a record of a commit's tree, parents and environment digest, `rco-passed-<tree>[-<parent>[-<parent>]]-env<digest>` (`envnone` when the environment is not detected; JSON adds `tree`, `parents` and `env` with each component, see [test environments](guide/test-environments.md); `os_version` is the distro release and the macOS or Windows version, not the kernel). CI saves it after the tests pass on that commit. A run of the direct set did not run every test, so its record ends in `-narrowed` (`rco tests --record`, or `--record --full` after a run of every test, or `--cautious`): a narrowed record still skips a run on the same tree and never starts a later selection (`passed.mode` is then `full`). `rco tests BASE HEAD --passed RECORD` (repeatable) reads records back, using only records with this run's environment digest: when a record's tree is `HEAD`'s tree, nothing is selected (`select` is `none`, `changed` is empty); otherwise the diff starts at the nearest record tree that is in the repo or that rebuilds exactly from its two parents with `git merge-tree` (a pull request's merge commit, which no branch keeps); otherwise `BASE`..`HEAD` as usual. The JSON adds `passed`: `mode` (`skip`, `incremental` or `full`), `tree`, `reason`, `records` and `env` (this run's digest, `null` when not detected, which always gives `full`). Keyed on the tree, it works for squash, rebase and merge commits, a merge queue, and the push after a merge. `--passed` does not combine with `--staged` or `--worktree`. `rco init --ci-tests` writes a workflow that does all of this; see [adopting rco](guide/adopting-rco.md#ci-that-runs-only-the-tests-that-matter-once-per-tree).

### `--os linux|windows|macos`: tests that matter on one OS (card 1618)

`rco tests --os windows` keeps the tests that matter on Windows: OS-sensitive tests (they use, or reach through test-side files, an API whose behavior differs by OS, such as `subprocess`, `socket`, `os.symlink` or `sys.platform`) plus tests marked for Windows. `--os macos` does the same for macOS. `--os linux` keeps every test except those marked Windows-only or macOS-only. Alone, it reads every test file at `HEAD`; with `BASE`, `HEAD`, `--staged`, `--worktree` or `--passed`, it intersects that OS set with the tests selected for the change. It works for every language rco reads, from universal signals (file names such as `foo_windows.go`, the annotation `rco:os=sensitive|windows|macos|linux|unix`) and per-language tables (pytest markers, Go `//go:build` tags, Rust `#[cfg(...)]`, and OS APIs of each language). The report schema is `rco.tests.os/1`: `os`, `tests`, `nodes`, `select`, `all_tests`, `counts` (test files per class) and `why` (each selected test's reason); with a change, `diff` holds the plain `rco tests` report. `--explain` with `--format md` prints the reasons. `--list` prints one path per line as usual. Rules, signals and limits: [OS test selection](guide/os-test-selection.md).

## `rco merge-check BRANCH... [--onto TARGET] [--base BASE] [--head HEAD] [--order] [--planned FILE [--card NAME] [--others FILE]]`

One command for the old triage, notice and plan (card 1397). It never merges, rebases or pushes anyone's branch. The stderr record line is the number of distinct paths in the `overlap` lists (default and `--order`).

- **Default (the check).** Per `BRANCH`: text conflicts onto `--onto` (default: the default branch), and whether the branch uses something this PR changed (`--base`..`--head`; `--base` defaults to the merge-base, `--head` to `HEAD`). A branch with no changed file and no changed contract used is reported `clean`; otherwise the report carries a structural brief (example below). Works with one branch. Exit 1 only on a text conflict, and stderr then says that conflicts were found and that exit 1 is not an error (card 1540); affected-branch findings do not change the exit code. Without `--onto`, the target is origin/HEAD, `main` or `master`; when none exists (a detached checkout), it is a usage error that names `--onto` (card 1542). With `--onto` and no `--base`, `--base` is the merge-base of `--onto` and `--head`, so no default branch is needed. Callers are found with the same qualified index as `rco diff`, in Python, JS/TS, Go, Rust, shell, and PowerShell. CLI, SQL, and route changes show up as files changed on both sides.
- **`--order`** (two or more branches). Each pair is compared against that pair's own merge-base, unless `--base` is given, in which case every pair uses that commit. For each ordered pair (A, B) it reports what A changes that B uses:

- **files changed on both:** where a textual merge can conflict.
- **uses:** lines in B's changed files that reference a symbol whose contract A changed or removed, resolved by the same qualified index as `rco diff` (Python, JS/TS, Go, Rust, shell, PowerShell). A symbol A only added is not a use.
- **module dependencies:** a module B changed that depends, in B's Forest, on a module where A changed or removed a contract, when no use above explains it.
- **tests:** test files that reach both A's and B's changed files through in-repo imports (the `rco tests` graph at BASE, A, and B). Run them on the merged result.
- **stacked:** B already has all of A's commits.

- **`--detail`.** Without it each of the lists above (files on both, uses, module dependencies, tests) shows its first 10 entries and the count of the rest, and the markdown report has a Summary (branch and pair counts, the pairs with text conflicts) right after the merge order; the JSON then adds `cut_from` ({list: full count}) to each pair that was cut. Text conflicts, the merge order and `needs_rebase` are never cut. With `--detail` every entry is listed and the JSON is as before (card 1565). On a 4-branch Terraform plan the markdown went from 387,167 bytes to 5,852.
- **exit code:** 1 means a pair has text conflicts (git merge-tree), 0 means every pair merges cleanly, 2 is a usage error; 1 is a finding, not a failure, and the report is complete.

The merge order puts B after A when B uses, depends on, or is stacked on A, layered like the Forest. Inside one step, the branch with the fewest text conflicts with the others comes first, so the branch that conflicts with the most merges last; the report then names the branches that, in that order, need a rebase for a text conflict with a branch merged before them (`needs_rebase` in the JSON; card 1541). A cycle is listed, and its branches share a layer. Changed files whose readers rco cannot see are listed per branch with the reason `rco tests` runs every test for them (a file that is not code, or a C source file in a repo whose CI runs a script test suite such as `runtest`; card 1543). Every report ends with what the plan cannot prove: a function body changed under an unchanged contract (only the shared tests see it), references the index does not resolve (calls across languages, dynamic dispatch, run-time imports, positional constructor arguments), and the fact that a clean pair is no proof the merged result works. Exit 1 when any pair has a finding.

An unchanged contract can still hide a behavior change, so tests still run (`rco tests` picks which).

**`--planned FILE`** (claim time, card 1229). Compares a card's planned file list with other cards' planned lists and with each `BRANCH`'s changed files (its merge-base with `--onto`, to its head), before any code exists. `FILE` (`-` for stdin) is one path per line, or a card's text with a `Planned files:` line (comma separated paths there, then `- path` lines, up to a blank line); a path ending in `/` is a directory, one with `*`, `?` or `**` is a glob, a plain path that is not at the target is a file the card plans to add. `--others FILE` is `{"schema": "rco.plans/1", "cards": [{"card": "1230", "files": [...]}, ...]}` where a card gives `files` or `detail` (its text). `--card NAME` labels this card in the report. For each other card or branch the report lists the files both plan to touch, the source modules both touch, and the source modules that depend on each other in the Forest of `--onto` (yours on theirs, theirs on yours). Tests, docs and non-source files count only as the same file. Pass the target as the one `BRANCH` when there are no open branches. It is a hint: exit 0 whatever it finds, 2 for a usage error, so it can never fail a claim; it reads git and the two lists, runs no LLM, and never sets a merge order (`--order` does that for branches that exist). The events line (`.rco/events.jsonl`) gets `planned`, `compared`, `flags` and `flagged` for the weekly count in [merge planning](design/merge-planning.md#weekly-measure-card-1229).

## `rco suspects [REV] [--diff [BASE [HEAD]]] [--staged | --worktree] [--min-confidence LEVEL] [--ignore GLOB] [--scope GLOB] [--strict]`

Lists lines worth a second look as candidates, never a verdict (card 1466). Each finding is `path`, `line`, `sign` (1 to 11), `rule`, `confidence` and a plain `why`; the JSON also holds the counts by sign and confidence, how many findings are below `--min-confidence`, and a note that no finding does not mean safe. It reads git objects only: `REV` (default `HEAD`), `--staged` (the index) or `--worktree` (tracked and untracked files that are not ignored). Files over 1.5 MB and binary files are skipped and counted. A comment line is not read, nor is a prose file, except for a key shape. A quoted value in the snippet is masked for credentials and keys.

- The 11 signs are listed in the README, with measured precision and recall for each. The rules read text shapes shared by many languages and never branch on a language id; `tests/ci/test_suspect_rules.py` fails when a registry language has no seeded case.
- Confidence is `high`, `medium` or `low`; the default `--min-confidence` is `medium`. A path under a test directory lowers a finding one step, except for the rules about tests (a skip added, a test deleted). One finding is kept per line and sign.
- `--diff` reads the lines a change adds (`BASE` and `HEAD` default as for `rco diff`), drops a line the base already had (a move or a reformat), and adds checks that only a change shows: an auth check or a CI gate step removed (sign 10), a file that gained network, process, dynamic-execution or secret-reading power (sign 11), a lock file changed without its manifest and vendored code edited (sign 9). `--scope GLOB` (repeatable, `--diff` only) lists changed files outside the stated paths.
- Exit 0 even with findings; `--strict` exits 1 when anything is listed; a usage error exits 2. The report is the same on every run.
- `--slice-mode files|symbols` adds an LLM-ready slice of the listed findings' files, read at the report's head (`head` in `--diff`). `files` sends each flagged file whole. `symbols` cuts each file down: a file of 80 lines or fewer is whole; in a file the Python parser accepts, the innermost function, method or class around each finding, plus the same-file functions one call away (callers and callees) and the short leading imports; in another code file with braces, the same from spans read with the shared scanner; otherwise, and for a finding outside every symbol, 20 lines either side of the finding. Ranges that overlap or touch merge, line numbers stay the file's own, and a file keeps at most 400 lines and the slice at most 4000 (neighbours one call away go first, then wide ranges shrink to windows around their findings). Every finding line stays in. JSON gains `slice_mode`, `slice_ranges` (`path`, `start`, `end`) and `slice` (blocks headed `=== path:start-end`); Markdown gains a `## slice` section after the unchanged report. Without the flag the output is unchanged. `rco.ci.suspect_slice.slice_texts(texts, hits, mode)` builds the same slice from in-memory texts, for a harness that reads packages rather than a git tree.
- It cannot prove code safe, will not catch a well-hidden backdoor, and does not read the code of a dependency. `tools/suspects_measure.py` measures it on the seeded sets in `tools/suspects_corpus.py`.

## `rco fingerprint --call MODULE:FUNCTION [--path DIR] [--key NAME[=ARG]] [--keys-from MODULE:ATTR] [--fields A,B] [--dir DIR] [--py-strings] [--generate N] [--seed N] [--pieces-json JSON] [--max-pieces N]`

Prints one JSON object of key to sha256: for each key, the hash of what `FUNCTION(text, arg)` returns for every text of a fixed corpus. It is the command a `[[tests.fingerprint]]` entry runs (see [test selection](guide/test-selection.md#scope-not-language)); it holds no language logic, and the keys are whatever the repo names.

- The function and the keys are the repo's. `--key NAME` is a key whose argument is `NAME`; `--key NAME=ARG` gives the function `ARG` (`--key plain=` passes the empty string). `--keys-from MODULE:ATTR` adds every key of a mapping or iterable the code defines, and adds none when the code does not have it. At least one key is needed.
- The corpus, in a fixed order: every text file under `--dir` (readable as UTF-8, 200000 bytes at most, sorted by path); with `--py-strings`, the string constants longer than one character of each Python file among them, right after the file; then `--generate N` random texts of one to `--max-pieces` pieces from `--pieces-json`, seeded by `--seed`. The same tree gives the same bytes.
- `--fields A,B` hashes those attributes of each result, not its `repr`. `--path DIR` (repeatable) is put first on the import path, relative to `--repo` (default `.`): the code measured is the tree it runs in, not the rco that started it. The function runs in a separate process for that reason.
- Exit 0 and the object on stdout; a usage error exits 2; an error in the function exits 3, which `rco tests` reads as "do not narrow".

## `rco baseline [--last N] [--since DATE] [--pr N] [--grep] [--max-files N] [--tasks]`

A per-commit token estimate on this repo, from its own history (card 1396). Nothing is replayed and no agent runs.

- The unit is the files each commit changed, nothing else: no import neighbors, no callers.
- With no flags, rco's estimate is the outlined changed parts of those files (`rco map --for` them against the commit's parent; see `parts` above), not the full files.
- `--grep` estimates one fixed run over the same files instead: `ctags -x` of the changed files plus a grep for those tag names inside them. Same commits, same skip rules, same JSON shape, so the two outputs can be compared commit by commit.
- `--last N` (default 10) and `--since DATE` pick the non-merge commits that changed code (a bare `YYYY-MM-DD` means midnight local time; `--last` still caps the count when both are given). Over a window this is the roll-up the old `metrics summary` gave.
- `--pr N` uses the commits of pull request N (its base..head), with the shared `--repo`. This is what the old `metrics measure` did, and the `rco init --metrics` CI step runs it.
- `--max-files N` (default 50) skips commits that change more code files than that. Root commits (also the oldest commit of a shallow clone) are skipped too, and both are counted.
- `--tasks` (card 1418) measures tokens to finish five fixed tasks instead of the per-commit estimate: T1 find a definition and open it, T2 which tests to run, T3 can a branch merge onto another, T4 contract changes of a commit, T5 merge order of two branches. It takes only `--max-files`, and prints `rco.baseline.tasks/1`: per task the truth answer and its source (git or ctags, never rco), and per side the steps, re-scans, tokens printed, tokens used, follow-up slice, task cost, density (used / cost) and whether the answer is correct. **It is a modeled agent, not a live agent run**: rco is charged only for the JSON fields the task reads (a judgement fixed in the code); grep and git are charged their full stdout plus re-scans and follow-ups. It needs `ctags` for the grep side. A task whose input the history lacks is reported as skipped. A run is in [rel021-tasks-c082ebd.md](baseline/rel021-tasks-c082ebd.md).
- Output is JSON you look up per commit: `commits[]` by `sha`, plus a summary. Tokens are tiktoken `o200k_base` with the `tokens` extra, otherwise an estimate labelled as one. Every number carries the git sha it was measured at. Exit 0, or 2 when no commit qualifies.

## `rco verify [SHA] [--schema FILE] [--openapi FILE] [--help-text CMD=FILE]...`

Renamed from `live` (card 1402); flags and behavior are the same.

Checks the map against real outputs that you captured. rco never runs repo code, so you capture what the running system says and pass in the files:

- `--schema` takes a SQL schema dump (`pg_dump --schema-only`, `sqlite3 db .schema`). Tables, views, and column names are compared; column types are not, because dumps spell them differently.
- `--openapi` takes an OpenAPI or Swagger JSON document, compared against the routes. Path parameters match in any spelling (`{id}`, `<int:id>`, `:id`), and an `ANY` route matches every method.
- `--help-text "tool run=run-help.txt"` takes a captured `tool run --help`, compared against that command's long flags.

`missing` means the live output has something the map lacks. `extra` means the map claims something the live output lacks. Exit 1 on any finding.

Nothing runs it automatically: `rco init` does not add it to CI. On this repo's own CLI it reported false positives from help text, and it does not compare subcommands (see [the `8730f35` comparison](baseline/main-8730f35-compare.md#other-commands-at-8730f35)).

## `rco init [--hooks] [--remove-hooks] [--no-config] [--no-ci] [--metrics] [--agents]`

One-step setup. It writes only files that don't exist yet, never overwrites one, and reports each file as wrote or kept. Everything it writes names only the nine current commands (card 1401):

- `rco.toml` with every setting commented out, so nothing changes until you edit it.
- `.github/workflows/rco.yml`. On a pull request, it puts `rco diff`, `rco tests` and `rco merge-check` against the other open PRs into the same base into the job summary and into a check run named `rco-report` (neutral, so it blocks nothing; a bot can read its summary through the check-runs API, which it cannot do for a job summary; skipped for a fork's pull request). On a push to the default branch, it runs `rco map --preload` with the store cached. Actions are pinned to full SHAs. It fails only on exit 2 or 3. With `--metrics`, the pull-request job also runs `rco baseline --pr` and uploads the `rco-report` artifact.
- With `--ci-tests`: `.github/workflows/rco-tests.yml`, a pytest job on pull requests, the merge queue and pushes to the default branch that runs only what `rco tests` selects and never reruns tests on a tree that already passed (`--record` and `--passed` above).
- With `--hooks`, a `post-merge` hook in git's hooks directory (`core.hooksPath` is honored). After a pull or merge it runs `rco map --preload --name <branch>` in the background, and it always exits 0, even without `rco` on `PATH`. If another post-merge hook is already there, it is kept, and you add the line by hand. `--remove-hooks` deletes the hook only if rco wrote it.
- With `--agents`, a short marked block at the top of each agent instruction file, telling the agent to run `rco map --for FILE...` (Markdown by default) before it reads code and to look parts up instead of reading files top to bottom, and after a compaction to rerun `rco map --for FILE...` (Markdown by default) instead of rereading the files. `AGENTS.md` is created if it is missing. `CLAUDE.md` gets `@AGENTS.md` inside the block (an agent that reads `CLAUDE.md` skips `AGENTS.md` when both exist), and `GEMINI.md` and `.github/copilot-instructions.md` get the block, but only when they already exist. The block sits between `<!-- rco:begin (rco init --agents) -->` and `<!-- rco:end -->`, after any `---` frontmatter, so a size cap cuts the end of your text and not the pointer. A rerun changes nothing (`kept: current`); rco only ever edits between those markers, keeps the file's line endings, and leaves a block with no end marker alone. A file over 16 KiB gets a warning (devin reads the first 16 KiB; codex caps at 32 KiB). The report names the marked `AGENTS.md` block's size in tokens, using the same estimate as `rco map` (tiktoken `o200k_base`, or characters / 3.5). With `.aider.conf.yml` that does not read `AGENTS.md`, the report asks you to add `read: [AGENTS.md]` by hand. With a `.cursor/` directory and no `.cursor/environment.json`, it writes one whose `install` line pins this rco version and runs `rco map --preload`. It writes `.mcp.json`, the project MCP client config that starts `rco mcp` (and `.cursor/mcp.json` when `.cursor/` exists), and keeps an existing one (`kept: exists; not overwritten`). Setup per platform and size caps are in [`docs/guide/cloud-agents.md`](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/cloud-agents.md).


## Structural brief (example)

The brief is generated from the contract diff and the caller index. It is not written by a model.

```markdown
### STRUCTURAL UPDATE REQUIRED
Module `auth_service` in the target branch updated its interface contracts.

#### Contract changes (upstream):
- REMOVED: `validateToken(token: string): boolean`
+ ADDED: `validateToken(token: string, options?: AuthOptions): Promise<AuthResult>`

#### Impacted files in your branch:
- `src/controllers/user_controller.ts` (calls `validateToken`)

#### Task:
Update callers in `src/controllers/user_controller.ts` to match the new `AuthResult` signature.
Do not re-read or modify unaffected modules.
```

## `rco touch`

```
rco touch SYMBOL [SYMBOL ...] [--from-file FILE] [--sha REF] [--ignore GLOB] [--list] [--cautious] [--format markdown|json] [--out FILE]
```

Prints callers, touched files, and selected tests for a planned list of symbols at `--sha` (default `HEAD`) before any diff exists. Uses the same import-graph and taint logic as `rco tests`. Names may be bare (`fn`), methods (`Class.method`), or qualified (`path/to/file.py:fn` or `pkg.mod:fn`). Names that match nothing or match more than one definition are reported rather than guessed (exit 1 when any symbol is unmatched or ambiguous, exit 0 when every symbol matches uniquely). Prints compact Markdown by default; pass `--format json` for JSON or `--list` for one test node per line.

## `rco mcp [--stdio]`

A thin MCP server for agents that call tools instead of running shell commands (card 1610). It speaks MCP over stdin/stdout as newline-delimited JSON-RPC 2.0 (one message per line), using only the standard library. It answers `initialize`, `ping`, `tools/list` and `tools/call`, ignores notifications, and exits 0 when stdin ends.

| Tool | Runs | Default format |
|---|---|---|
| `rco_map_for` (`files`) | `rco map --for FILE...` | compact Markdown |
| `rco_touch` (`symbols`, `sha`) | `rco touch SYMBOL...` | compact Markdown |
| `rco_tests` (`base`, `head`, `worktree`, `staged`) | `rco tests [BASE [HEAD]]` | JSON |
| `rco_suspects` (`rev`, `diff`, `base`, `head`, `worktree`, `min_confidence`) | `rco suspects` | JSON |
| `rco_doc_sync` (`diff`, `strict`, `ignore`, `sha`) | `rco map --doc-sync` | compact Markdown |

Every tool also takes `repo` and `format` (`markdown` or `json`), which override the default. A tool returns exactly what its command printed on stdout, followed by what it printed on stderr (the measured `rco:` line). Exit 0 and exit 1 (a result, such as an unmatched `rco touch` symbol) are normal results; any other exit sets `isError`. Bad tool arguments are a result with `isError`, not a protocol error. `--repo`, `--format` and `--out` are accepted as on every command but not used: each tool call names its own repo and format.

Client config, written by `rco init --agents` as `.mcp.json`:

```json
{"mcpServers":{"rco":{"args":["mcp"],"command":"rco"}}}
```
