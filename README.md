# repo-context-optimizer

`rco` gives a coding agent a map of a repo as JSON: the signatures of each file, how modules fit together, and the parts of a file that changed. The agent looks parts up instead of reading files top to bottom or grepping, so it can spend fewer tokens finding its way around; [rco vs grep](#rco-vs-grep) shows where that holds and where it does not. No model, no keys, and no network except tiktoken's one-time encoding download when the tokens extra is installed.

```
pip install repo-context-optimizer   # installs the `rco` command
```

### If you are an agent

## rco: look up the map before the code
- Run `rco map --preload` once per checkout.
- Before you read code, run `rco map --for FILE...` for the files you will touch. It prints JSON.
- Do not read a source file top to bottom: `parts` has each `--for` file's nodes and what `changed` against `base`. Open the file only to edit at the part you looked up.
- The map is JSON, not text to grep: look things up with `rco map --get NAME`, `--search REGEX` or `--list [KIND|PATH]` (each returns a list). Open a raw file only when the map does not answer.
- If `built.behind` is not 0, run `rco map --preload` and map again; read any file in `built.differs` directly. If `built.source` is `worktree`, the map already has those uncommitted edits.
- After a compaction, rerun `rco map --for FILE...` instead of rereading the files.

## The problem, and the proof

An agent that has to change a file usually greps for names, then reads whole files to see the signatures around them. Most of those tokens are spent finding its way, not editing. rco computes the outline from git once and hands back only the parts asked for.

Figures below were measured with the earlier replay definition (changed files plus their one-hop imports, budget 12000, tiktoken `o200k_base`) at rco `8730f35`, unless a row names another sha. They estimate what an agent would read with and without rco; they are not a test of an agent. They have not been remeasured with `rco baseline`. Source: [the `8730f35` comparison](docs/baseline/main-8730f35-compare.md).

- **Saved 45% to 65% of tokens on our own repos** since 1 Nov 2026 (win/tie/loss): md2xarticle `e0eee6f` 45.2% (18 commits, 13/5/0), this repo 62.5% (149, 121/20/8), the-mill `f6daf98` 64.8% (298, 205/88/5).
- **rco lost on 13 commits**, all after the same-folder import change, where the map followed those imports and cost more than reading the files.
- **grep and ctags saved more on the same commits.** Where rco sent a map, % saved for rco / aider's map at rco's size / ctags / grep of changed names: this repo (129 commits) 63.7 / 63.7 / 67.8 / 71.0, the-mill (210) 71.1 / 71.2 / 71.5 / 73.5. ctags and grep there borrowed rco's import graph and changed-name list, so a compact outline, not rco alone, is what saves the tokens.
- **Not measured: whether an agent does its task better.** That needs the same task run with and without rco.

## rco vs grep

One row per command and flag, including the jobs folded into `map`, `baseline` and `merge-check`, next to the grep, git or ctags sequence it replaces. Measured on rco's own tree at release/0.1.9 `3665ac360ffc`, tiktoken `cl100k_base` of what each sequence prints, rco seconds cold / warm; answers checked against the AST, `git merge-tree` or a mutant test run. Exact sequences and caveats: [docs/baseline/rel019-vs-grep.md](docs/baseline/rel019-vs-grep.md). Rows still on an old command name ran under it, because its card had not landed.

| rco | replaces | tokens rco / grep | seconds rco / grep | right? rco / grep | fewer tokens |
|---|---|---|---|---|---|
| `map --for` (was pack) | grep imports, then defs of each import | 14,850 / 4,012 | 2.01, 0.63 / 0.005 | yes / yes | grep |
| `map --list PATH` / `KIND` | grep `def`/`class` in a file / the repo | 1,240 / 186; 15,516 / 2,297 | 1.32, 0.54 / 0.003; 1.36, 0.57 / 0.011 | 12 of 13 / 13 of 13; yes / 9 false hits | grep |
| `map --search NAME` (4 names) | `git grep -F NAME` | 33 to 140 / 674 to 10,545 | 1.27 to 1.49, 0.55 to 0.63 / 0.006 to 0.008 | yes / yes | rco, 16x to 89x |
| `map --search` prose (3 phrases) | `git grep` | 1 / 57 to 416 | about 1.3, 0.59 / 0.006 | empty / found 2 to 7 lines | grep |
| `map --get NAME` | `git grep` its `def` | 55 / 64 | 1.32, 0.54 / 0.028 | signature, no file or line (fixed since, card 1409) / yes | grep |
| `map --preload` (was update; ran as update) | `ctags -R` | 1,364 / 3 | 1.92, 0.15 / 0.032 | stores the map, but `map` is no faster after it (open, card 1403) | ctags |
| `tree --for PATH` / `tree` | grep defs / `ctags -x -R` | 10,585 / 6,119; 110,853 / 98,703 | 0.23, 0.20 / 0.003; 0.56, 0.21 / 0.026 | public API only, by design / all defs | grep; about a tie |
| `forest` | two `git grep` import counts | 10,519 / 457 | 0.88, 0.24 / 0.127 | same sets (rco prints all modules) | grep |
| `diff` (and `--staged`, `--worktree`) | `git diff -U0` grepped for defs | 2,866 / 122 | 0.92, 0.20 / 0.003 | 6 of 6 plus callers / 4 of 6 | grep, but rco is right |
| `tests` (was affected; and `--list`, `--staged`, `--worktree`) | `git diff --name-only`, `rg -l` importers | 788 / 37 | 1.02, 0.27 / 0.021 | both pick the failing test; rco 45 of 129 files, grep 2 | grep |
| `tests --ignore GLOB` | `git diff --name-only`, `grep -v` | 1 / 0 | 0.76, 0.23 / 0.004 | nothing to run / same | tie |
| `verify --schema` (was live) | `diff` of the two dumps | 121 / 282 | 0.16, 0.14 / 0.002 | 3 of 3 / unreadable | rco |
| `verify --openapi` | grep paths and routes | 104 / 52 | 0.16, 0.16 / 0.004 | 2 of 2 / yes, by eye | grep, but rco answers directly |
| `verify --help-text` | grep flags in help and code | 266 / 101 | 0.68, 0.34 / 0.128 | **wrong**: 7 false missing (fixed since, card 1408) / yes | grep |
| `merge-check BRANCH --onto` (was triage) | `git merge-tree` | 43,100 / 4 | 2.70, 0.55 / 0.004 | **wrong**: false not clean (fixed since, card 1407) / yes | git |
| `merge-check --base --head` (was notice) | `git diff`, `grep -w` names per branch | 28,662 / 211 | 2.98, 0.81 / 0.021 | same answer | grep |
| `merge-check --order` (was plan) | `git merge-tree` per pair | 74,852 / 120 | 10.89, 3.30 / 0.019 | **wrong**: false cycle (open, card 1406, PR #162) / found the conflicts | git |
| `baseline --last N` (was replay) | `git show` changed files, `wc -c` | 564 / 3 | 4.55, 2.04 / 0.164 | estimate / without-rco side only | rco-only job |
| `baseline --since DATE` (was metrics summary) | the same loop | 1,345 / 4 | 10.34, 5.32 / 0.455 | estimate / without-rco side only | rco-only job |
| `baseline --pr N` (was metrics measure) | `git diff` and `git show` of the PR | 306 / 3 | 1.76, 0.67 / 0.017 | yes with the PR base and head set / without-rco side only | rco-only job |
| `baseline --grep` / `init` | none | 559; about 40 | 0.72 / 0.13 | yes; init still writes old names (open, card 1401) | not compared |

Grep or git was faster on every row (0.002 to 0.13 s, against rco's 0.15 to 11 s cold and 0.14 to 3.3 s warm) and used fewer tokens on most. rco wins on finding a name (`map --search`), on contract changes grep misses (`diff`), on reading drift out of a schema dump (`verify --schema`), and on jobs grep has no sequence for (`baseline`). Of the three wrong answers, 1407 and 1408 are fixed on release/0.1.9 since this run and 1406 is open; the table is rerun once 1406 lands.

## 30-second start

```
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
cd your-repo
rco baseline                    # does it help on your repo? estimates your last 10 code commits
rco baseline --grep             # the same commits, estimated for grep plus ctags
rco map --for src/cli.py        # what an agent looks up before editing src/cli.py
rco init --agents               # point AGENTS.md and similar files at `rco map`
```

Every command prints JSON by default (`--format markdown` renders the same object) and needs no setup: the map is built from git and cached in `.rco/` as it is read.

## Commands

Nine commands. Every command also takes `--repo PATH` (the repository, default `.`), `--format json|markdown` (default `json`) and `--out FILE` (write the report to a file).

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
| `--no-config` / `--no-ci` | skips `rco.toml` or the workflow | setting up only part |

Exit codes, JSON fields and examples are in [docs/commands.md](docs/commands.md).

## Languages and repo types

| Status | Languages and repo types | Token savings (sha on each row of the matrix) |
|---|---|---|
| ✅ shipped in 0.1.8 | Python, SQL, JavaScript and TypeScript, Go, shell, PowerShell | Python 57.3% to 86.3%; TS/JS 77.4%; Go 83.4%; shell 0%; SQL and PowerShell not measured |
| 🟡 partial | Rust: 37 of 105 files resolved an import on the 0.1.8 run | ripgrep 10.8% at `8730f35` |
| 🔵 on `main`, not released | Java, C#, Kotlin, PHP, Ruby, CSS, Swift | Java 82.6%; C# 78.5% and 60.6%; PHP 62.4%; Ruby 38.7%; CSS-only 40.1%; Swift 56.6% at `14467c9` |
| 🗓️ not in this ship | C and C++, COBOL | not measured |
| ⚪ fallback | Any other language: the file shows by path | not measured |
| ✅ repo types | Single package, monorepo, polyglot, submodules (skipped with a note), LFS (opaque), empty repo | not measured by type |

Every number is from the [support matrix](docs/support-matrix.md), which gives the sha and source of each.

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

- **Deterministic.** The same commit gives the same output. Trees are canonical JSON, and golden tests compare the bytes of whole maps.
- **One design for every language.** Each language is a package under `lang/` on a shared scanner; a test fails if any other module branches on a language name.
- **Checked.** Tests and a wheel smoke test run in CI, the cache protocol is model-checked with SPIN, and a hygiene check looks for secrets and personal identifiers.
- **Measured, not asserted.** Savings come from real history with losses counted, and each number names its sha.

Layers and the module behind each command: [docs/architecture.md](docs/architecture.md). Design, roadmap and process: [docs/design/](docs/design/).

## Documentation

- [Commands](docs/commands.md), [support matrix](docs/support-matrix.md), [architecture](docs/architecture.md)
- [Adopting rco](docs/guide/adopting-rco.md), [GitHub setup](docs/github-setup.md), [cloud agents](docs/guide/cloud-agents.md)
- [Changelog](CHANGELOG.md)

## License

MIT. See [LICENSE](LICENSE).
