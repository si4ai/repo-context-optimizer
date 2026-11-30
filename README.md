# repo-context-optimizer

`rco` gives a coding agent a map of a repo as JSON: the signatures of each file, how modules fit together, and the parts of a file that changed. The agent looks parts up instead of reading files top to bottom or grepping, so it can spend fewer tokens finding its way around; [rco vs grep](#rco-vs-grep) shows where that holds and where it does not. No model, no keys, and no network except tiktoken's one-time encoding download when the tokens extra is installed. Install with `pip install repo-context-optimizer`.

### If you are an agent

## rco: look up the map before the code
- Run `rco map --preload` once per checkout.
- Before you read code, run `rco map --for FILE...` for the files you will touch. It prints JSON.
- Do not read a source file top to bottom: `parts` has each `--for` file's nodes and what `changed` against `base`. Open the file only to edit at the part you looked up.
- The map is JSON, not text to grep: look things up with `rco map --get NAME`, `--search REGEX` or `--list [KIND|PATH]` (each returns a list). Open a raw file only when the map does not answer.
- If `built.behind` is not 0, run `rco map --preload` and map again; read any file in `built.differs` directly. If `built.source` is `worktree`, the map already has those uncommitted edits.
- To test a change, run `pytest $(rco tests BASE HEAD --list)` instead of the full suite.
- After a compaction, rerun `rco map --for FILE...` instead of rereading the files.

## The problem, and the proof

An agent that has to change a file usually greps for names, then reads whole files to see the signatures around them. Most of those tokens are spent finding its way, not editing. rco computes the outline from git once and hands back only the parts asked for.

Figures below were measured with the earlier replay definition (changed files plus their one-hop imports, budget 12000, tiktoken `o200k_base`) at rco `8730f35`, unless a row names another sha. They estimate what an agent would read with and without rco; they are not a test of an agent. They have not been remeasured with `rco baseline`. Source: [the `8730f35` comparison](docs/baseline/main-8730f35-compare.md).

- **Saved 45% to 65% of tokens on our own repos** since 1 Nov 2026 (win/tie/loss): md2xarticle `e0eee6f` 45.2% (18 commits, 13/5/0), this repo 62.5% (149, 121/20/8), the-mill `f6daf98` 64.8% (298, 205/88/5). **rco lost on 13 commits**, all after the same-folder import change, where the map followed those imports and cost more than reading the files.
- **grep and ctags saved more on the same commits.** Where rco sent a map, % saved for rco / aider's map at rco's size / ctags / grep of changed names: this repo (129 commits) 63.7 / 63.7 / 67.8 / 71.0, the-mill (210) 71.1 / 71.2 / 71.5 / 73.5. ctags and grep there borrowed rco's import graph and changed-name list, so a compact outline, not rco alone, is what saves the tokens.
- **Not measured: whether an agent does its task better.** That needs the same task run with and without rco.

## rco vs grep

One row per command and flag, including the jobs folded into `map`, `baseline` and `merge-check`, next to the grep, git or ctags sequence it replaces. Measured on rco's own tree at release/0.1.9 `30d1562390e3`, after bug cards 1406 to 1409 landed: tiktoken `cl100k_base` of what each sequence prints, rco seconds cold, warm / grep; answers checked against the AST, `git merge-tree` or a mutant test run. Two figures on a merge-check row: old PRs onto `3665ac3`; three open PRs onto `30d1562`. Every row and caveat: [docs/baseline/rel019-30d1562-vs-grep.md](docs/baseline/rel019-30d1562-vs-grep.md).

| rco | replaces | tokens rco / grep | seconds rco / grep | right? rco / grep | fewer tokens |
|---|---|---|---|---|---|
| `map --for` (was pack) | grep imports, then defs of each import | 19,696 / 3,346 | 2.73, 0.94 / 0.006 | 9 of 9 / 8 of 9 | grep, 5.9x |
| `map --list PATH` / `KIND` | grep `def`/`class` in a file / `git grep class` | 2,308 / 242; 29,336 / 2,228 | 2.01, 0.91 / 0.003; 1.95, 0.91 / 0.012 | 13 of 17, skips private and nested / 17 of 17; 131 of 152 classes / 163 lines, some false | grep |
| `map --search NAME` (5 names) | `git grep -F NAME` | 50 to 402 / 716 to 12,359 | 1.85 to 2.01, 0.86 to 0.92 / 0.006 to 0.035 | yes / yes | rco, 8.9x to 119x |
| `map --search` prose (3 phrases) | `git grep` | 1 / 85 to 511 | 1.83 to 1.89, 0.84 to 0.95 / 0.006 to 0.009 | **empty** (open gap) / 3 to 6 lines | grep |
| `map --get NAME` | `git grep` its `def` | 81 / 64 | 1.98, 1.03 / 0.037 | path, lines and signature (card 1409 fixed) / yes, plus a docs hit | about a tie |
| `map --preload` (was update) / `--clear` | `ctags -R` / none | 1,521 / 3; 19 | 2.50, 0.19 / 0.068; 0.37, 2.50 | stores the map, but `map` is no faster after it (open gap) / tags built | ctags |
| `tree --for PATH` / `tree` | grep defs / `ctags -x` | 18,297 / 6,670; 171,383 / 102,457 | 0.31, 0.21 / 0.004; 0.74, 0.33 / 0.034 | public API only, by design / all defs | grep, 2.7x; 1.7x |
| `forest` | two `git grep` import counts | 11,023 / 466 | 1.27, 0.34 / 0.186 | same sets | grep, 24x |
| `diff` (and `--staged`, `--worktree`) | `git diff -U0` grepped for defs | 2,866 to 2,870 / 122 to 592 | 1.21 to 1.53, 0.27 to 0.31 / 0.005 to 0.030 | all, with field changes and callers / misses the fields | grep, but only rco is right |
| `tests` (was affected; and `--list`, `--staged`, `--worktree`) | `git diff --name-only`, `rg -l` importers | 5,044 to 6,094 / 7 to 37 | 2.47 to 2.76, 1.69 to 2.01 / 0.022 to 0.032 | both pick the failing file; rco 48 files (313 test IDs), grep 2 | grep |
| `tests --ignore GLOB` | `grep -v` | 1 / 0 | 1.09, 0.45 / 0.004 | nothing to run / same | tie |
| `verify --schema` (was live) | `diff` of the two dumps | 121 / 282 | 0.21, 0.18 / 0.009 | 3 of 3 / unreadable | rco |
| `verify --openapi` | grep paths and routes | 104 / 52 | 0.20, 0.18 / 0.005 | 2 of 2 / by eye | grep, but rco answers directly |
| `verify --help-text` | grep flags in help and code | 47 / 143 | 0.87, 0.46 / 0.202 | 0 findings, correct (card 1408 fixed) / correct | rco, 3x |
| `merge-check BRANCH --onto` (was triage) | `git merge-tree` | 231 / 4; 708 / 101 | 3.51, 0.80 / 0.010; 5.13, 1.65 / 0.026 | same as git (card 1407 fixed) | git |
| `merge-check --base --head` (was notice) | `git diff`, `grep -w` names per branch | 500 / 211 | 3.76, 1.01 / 0.023 | same answer | grep, 2.4x |
| `merge-check --order` (was plan) | `git merge-tree` per pair | 4,849 / 120; 2,084 / 101 | 8.38, 1.92 / 0.028; 4.38, 1.36 / 0.019 | same order and conflicts as git, no false cycle (card 1406 fixed) | git |
| `baseline --last N` / `--since DATE` / `--pr N` (was replay, metrics) | `git show` changed files, `wc -c` | 306 to 3,077 / 3 to 4 | 2.63 to 26.23, 0.79 to 14.78 / 0.018 to 1.090 | estimate / without-rco side only | rco-only job |
| `baseline --grep` / `init` | none | 574; not counted | 0.80, 0.72 | yes; init writes only current names | not compared |

![Tokens printed per command and flag, rco vs grep, log scale](docs/img/rco-vs-grep-tokens.svg)

Grep or git was faster on every row (0.002 to 1.1 s, against rco's 0.2 to 26 s cold and 0.2 to 15 s warm) and printed fewer tokens on most. rco wins on finding a name (`map --search`), on contract changes grep misses (`diff`), on drift in a schema dump or help text (`verify`), and on a job grep has no sequence for (`baseline`). Bug cards 1406 to 1409 are fixed and verified in this run. Open gaps: prose search returns nothing; `map --preload` gives no speedup (median 2.45 s with no store, 2.69 s right after a preload, 5 runs each); `tests` is a safe superset, 48 files where 1 fails.

## 30-second start

```
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
cd your-repo
rco baseline                    # does it help on your repo? estimates your last 10 code commits
rco baseline --grep             # the same commits, estimated for grep plus ctags
rco map --for src/cli.py        # what an agent looks up before editing src/cli.py
rco init --agents               # point AGENTS.md and similar files at `rco map`
```

**CI runs only the tests that matter, and never reruns tests that already passed on the same code.** `rco tests` picks the tests a change can reach; with `--passed` it picks nothing when the tree under test already passed, and only the tests for what changed since when it did not. It keys on the git tree, so squash, rebase and merge commits, a merge queue, and the push after a merge all get it. On this repo, PR #190's merge-queue run reran 932 tests (about 5 min) that its pull request had already passed; with `--passed` that run selects none. `rco init --ci-tests` writes the workflow. Setting rco up for a team repo: [adopting rco](docs/guide/adopting-rco.md), then [GitHub setup](docs/github-setup.md).

## Commands

Nine commands, no setup: the map is built from git and cached in `.rco/` as it is read. Every command prints JSON by default and also takes `--repo PATH` (default `.`), `--format json|markdown` (markdown renders the same object) and `--out FILE`.

```mermaid
flowchart LR
    rco((rco)) --> map["map<br/>--for --list --search --get<br/>--preload --clear --name"] & tree["tree<br/>--for"] & forest["forest"]
    rco --> diff["diff<br/>--staged --worktree"] & tests["tests<br/>--staged --worktree<br/>--ignore --list<br/>--passed --record"] & mc["merge-check<br/>--onto --base --head<br/>--order"]
    rco --> baseline["baseline<br/>--last --since --grep<br/>--pr --max-files"] & verify["verify<br/>--schema --openapi<br/>--help-text"] & init["init<br/>--agents --hooks --remove-hooks<br/>--metrics --ci-tests<br/>--no-config --no-ci"]
```

| Command and flag | what it does | what it is for |
|---|---|---|
| `rco map` | the repo map at a commit (default `HEAD`) as JSON: the Forest plus every Tree; fills the cache as it reads | an agent's first look at a repo |
| `--for FILE...` | only the modules that own those files and their neighbors, the signatures of the files they import, and each file's `parts` and what `changed` | before editing: what to know about those files without reading them |
| `--list [KIND\|PATH]` / `--search REGEX` / `--get NAME` | nodes from the map as a JSON list, filtered by kind or path, by name pattern, or by exact name | looking a name up instead of grepping |
| `--preload [--name NAME]` | builds and stores the map for a commit ahead of time and moves a named pointer (default `main`) | warming the cache in CI or after a merge |
| `--clear [--name NAME]` | empties this repo's cache (Trees, prose, pointers); never touches git or sources | starting the cache over |
| `rco tree` | the Trees (signatures) of a commit | reading a module's contract |
| `--for PATH...` | only the modules that own those paths | narrowing to one area |
| `rco forest` | how the modules fit together at a commit | seeing the shape of a repo |
| `rco diff` | added, removed and changed signatures, flags, columns and routes between two commits, with callers | reviewing what a change does to its contract |
| `--staged` / `--worktree` | diffs the index or the working tree against `HEAD` | checking edits before you commit |
| `rco tests` | the tests that can see the changes between two commits, through imports and file names | running only the tests a change can affect |
| `--staged` / `--worktree` | uses the index or working tree as the head | picking tests before you commit |
| `--ignore GLOB` | drops changed paths no test reads (repeatable) | keeping data-only changes from running everything |
| `--list` | the pytest node IDs a change reaches (or whole test files), one per line | feeding `pytest` in CI |
| `--record` / `--passed RECORD` | `--record` names `HEAD`'s tree and parents; `--passed` (repeatable) takes records of trees that passed: none when `HEAD`'s tree is one, else the diff from the nearest, else `BASE` | never rerunning tests on code that already passed |
| `rco merge-check` | per `BRANCH` given: text conflicts onto `--onto` (default branch), and whether it uses what this PR (`--base`..`--head`) changed; exit 1 only on a text conflict | knowing before a merge which branches break |
| `--order` | for two or more branches: what each changes that another uses, and a safe merge order | planning the order of several merges |
| `rco baseline` | per-commit token estimate of the outlined changed parts over the last 10 code commits | finding out whether rco helps on your repo |
| `--last N` / `--since DATE` | which commits to estimate | A longer window, or a roll-up since a date |
| `--grep` | the same commits estimated for one fixed ctags plus grep run | comparing rco with grep on your own history |
| `--pr N` | the commits of pull request N | measuring one pull request in CI |
| `--max-files N` | skips commits that change more code files (default 50) | keeping bulk changes out of the estimate |
| `rco verify` | compares the map with real outputs you captured; exit 1 on a mismatch | proving the map matches the running system |
| `--schema` / `--openapi` / `--help-text CMD=FILE` | A SQL schema dump, an OpenAPI document, or a saved `--help` (repeatable) | checking tables, routes or CLI flags |
| `rco init` | writes `rco.toml` and a CI report job, keeping any file that exists | one-step setup |
| `--agents` | writes the agent block above into `AGENTS.md` and similar files | pointing agents at the map |
| `--hooks` / `--remove-hooks` | adds or removes a post-merge hook that preloads the map | keeping the cache warm locally |
| `--metrics` | adds a CI step that runs `baseline --pr` and uploads the report | tracking savings per pull request |
| `--ci-tests` | writes `.github/workflows/rco-tests.yml`: pytest on what `rco tests` selects, records each green tree, reads earlier records back | CI that runs only the tests that matter, once per tree |
| `--no-config` / `--no-ci` | skips `rco.toml` or the workflow | setting up only part |

```mermaid
flowchart LR
    G["git commit"] -->|"map reads a commit not stored yet: lazy fill"| S[("store in .rco/<br/>Trees keyed by content hash<br/>commits indexed by sha, named pointers")]
    G -->|"map --preload: fill ahead, move a pointer"| S
    C["map --clear"] -->|"empties Trees, prose, pointers; never git"| S
```

The cache: `map` fills it lazily, `--preload` fills it ahead, `--clear` empties it, and entries are keyed by content, so a rerun writes nothing new. Exit codes, JSON fields and examples are in [docs/commands.md](docs/commands.md).

## Languages, repo types and upcoming work

| Status | Languages and repo types | Token savings (the [support matrix](docs/support-matrix.md) gives each sha and source) |
|---|---|---|
| ✅ shipped in 0.1.9 | Python, SQL, JavaScript and TypeScript, Go, shell, PowerShell | Python 57.3% to 86.3%; TS/JS 77.4%; Go 83.4%; shell 0%; SQL and PowerShell not measured |
| ✅ shipped in 0.1.9, new | Java, C#, Kotlin, PHP, Ruby, CSS, Swift | Java 82.6%; C# 78.5% and 60.6%; PHP 62.4%; Ruby 38.7%; CSS-only 40.1%; Swift 56.6% (each at the sha in the matrix) |
| 🟡 partial | Rust: 37 of 105 files resolved an import on the 0.1.8 run | ripgrep 10.8% at `8730f35` |
| 🗓️ upcoming, 0.2.0 | Languages: C and C++, COBOL | not measured |
| 🗓️ upcoming, no date | A concept classifier for prose (`map --search` matches only node and module names today, so a prose phrase finds nothing); richer map nodes (signatures, imports, callers) and other optimizations in progress | not measured |
| ⚪ fallback | Any other language: the file shows by path | not measured |
| ✅ repo types | Single package, monorepo, polyglot, submodules (skipped with a note), LFS (opaque), empty repo | not measured by type |

## How rco is built

```mermaid
flowchart TB
    A["9 commands<br/>commands/: one Spec each"] --> B["Map layer<br/>core/: build, forest, diff, refs"]
    B --> S["Cache<br/>store/: SQLite, filled on read"]
    B --> C["File graph<br/>imports, edges"]
    C --> D["Language registry"]
    D --> E["lang/&lt;language&gt;/ on a shared engine"]
    E --> F["Shared base<br/>gitread, canon, model, output"]
```

Deterministic, one design for every language, checked in CI and with SPIN, and measured with losses counted: [docs/architecture.md](docs/architecture.md) has why, the layers and the module behind each command. Design, roadmap and process: [docs/design/](docs/design/).

## Documentation and license

[Commands](docs/commands.md), [support matrix](docs/support-matrix.md), [architecture](docs/architecture.md), [adopting rco](docs/guide/adopting-rco.md), [GitHub setup](docs/github-setup.md), [cloud agents](docs/guide/cloud-agents.md), [changelog](CHANGELOG.md). MIT; see [LICENSE](LICENSE).
