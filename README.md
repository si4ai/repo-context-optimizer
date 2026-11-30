# repo-context-optimizer

`rco` tells a coding agent which files to read first for a change, and shows it the contracts of the files they import, so it spends fewer tokens finding its way around a repo. No model, no keys, and no network except tiktoken's one-time encoding download when the tokens extra is installed.

```
pip install repo-context-optimizer   # installs the `rco` command
```

### If you are an agent

## rco: look up the map before the code
- Run `rco update` once per checkout.
- Before you read code, run `rco map --for FILE...` for the files you will touch. It prints JSON.
- Do not read a source file top to bottom: `parts` has each `--for` file's nodes and what `changed` against `base`. Open the file only to edit at the part you looked up.
- The map is JSON, not text to grep: look things up with `rco map --get NAME`, `--search REGEX` or `--list [KIND|PATH]` (each returns a list). Open a raw file only when the map does not answer.
- If `built.behind` is not 0, run `rco update` and map again; read any file in `built.differs` directly. If `built.source` is `worktree`, the map already has those uncommitted edits.
- After a compaction, rerun `rco map --for FILE...` instead of rereading the files.

## What it saves, and where it loses

Measured with `rco replay` at rco `8730f35` (tiktoken `o200k_base`, budget 12000), unless a row names another sha. The estimate is what an agent would read with rco versus without it. It is not a test of an agent. Replay figures at `8730f35` have not been redone on current `main`; pack timing was, at `ebf039f`.

- **Our repos save about 45% to 65% of tokens.** Since 1 Nov 2026, total tokens saved (win/tie/loss versus reading the files): [md2xarticle](https://github.com/si4ai/md2xarticle) `e0eee6f` 45.2% (18 commits, 13/5/0), this repo `8730f35` 62.5% (149, 121/20/8), [the-mill](https://github.com/si4ai/the-mill) `f6daf98` 64.8% (298, 205/88/5). A skipped pack is a tie.
- **rco cost more than reading the files on 13 of those commits** (8 on this repo, 5 on the-mill, none of the 60 last-10 commits on six outside repos). All 13 follow the same-folder import change: the pack follows those imports, the skip no longer fires, and a Forest of related modules can ship. Replay's import graph still disagrees with pack, so part of each loss may be accounting.
- **On commits where rco sends a pack, rco, aider's map at the same size, and a ctags outline stay within a few points.** Same-token totals for rco / aider at rco's size / ctags / grep of changed names: this repo (129 commits) 63.7 / 63.7 / 67.8 / 71.0; the-mill (210) 71.1 / 71.2 / 71.5 / 73.5; transformers (10) 86.3 / 86.5 / 86.3 / 88.8. A compact outline is what saves the tokens, so the saving alone does not set rco apart. The 71.1% is not the 64.8% all-commit figure.
- **It loses on wide modules.** At the same size, aider's map covers more of the imported files on the-mill (3184 vs 2792 of 5353) and on transformers (109 vs 45 of 234).
- **Call sites still lag a grep of the changed names.** rco's own meter is 541/541 on this repo and 242/242 on the-mill, and that meter is not grep. Line-level grep of changed public names in importers, 26 the-mill commits: 7162 grep hits in 581 files; the pack held 239 call-site lines, and a pack line appeared in 219 of those 581 files. 25 commits on this repo: 5402 hits, 300 files, 483 pack lines, 210/300 files. Every pack call-site line was a grep hit. The pack keeps the first use per importer and name.
- **A warm pack is fast; a cold pack on a large repo is still slow.** Isolated runs (fresh facts DB per worker), rco `ebf039f`, 12000-token budget, seconds cold / warm / warm after a small edit, at 1 and 8 workers: the-mill 7.71 / 0.72 / 1.07 and 5.24 / 0.70 / 1.05; django 15.30 / 2.67 / 3.29 and 11.55 / 2.77 / 3.81; transformers 53.62 / 8.12 / 9.93 and 37.65 / 8.02 / 11.22. Packs were byte-identical at 1, 4 and 8 workers, cold and warm. The cache is the speedup; 8 workers cut cold time by a quarter to a third, and 4 workers get nearly all of that. On replay commits (shared box, not isolated, rco `8730f35`) median seconds for rco / aider at rco's size / ctags: the-mill 2.90 / 1.98 / 0.01, transformers 18.6 / 43.6 / 0.14.
- **Not measured: whether an agent does its task better.** That needs the same task run with and without rco, and it has not been run.

By language and repo type, with the sha each number was measured at, see the [support matrix](docs/support-matrix.md).

## 30-second start

```
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
cd your-repo

rco replay                      # does it help on your repo? replays your last 10 code commits
rco map --for src/cli.py        # what an agent looks up before editing src/cli.py
rco init --agents               # point AGENTS.md and similar files at `rco map`
```

`rco replay` needs no setup and no agent, and it says so plainly when rco does not win. `rco map --for` prints JSON: the modules that contain those files and their neighbors, and the signatures of the files they import (one hop), and the parts of your own files (their nodes, and what changed against a base) to look up instead of reading them top to bottom.

## How it works

```mermaid
flowchart TB
    A["16 commands<br/>commands/, measure/, ci/"] --> B["Map layer<br/>core/: build, forest, refs"]
    B --> C["File graph<br/>imports, edges"]
    C --> D["Language registry"]
    D --> E["lang/&lt;language&gt;/ on a shared engine"]
    E --> F["Shared base<br/>gitread, canon, model, output"]
```

Code computes everything: Trees (the signatures of each file), the import graph and the Forest (how modules fit together). The map is built from those. The full layer diagram and the module behind each command are in [docs/architecture.md](docs/architecture.md).

**Terms.** A *contract* is the public signatures and types rco extracts from a file (a Tree). The *owning module* is the module that contains a file. *One hop* means the in-repo files a file imports, or the files that import it, and not their imports in turn. *W/T/L* is the count of commits where rco used fewer tokens than reading the files (win), the same number (tie), or more (loss). A *clean* hint from `rco triage` means no changed file and no changed contract is used; a *structural* hint names the contract that changed and the files that need an update. Triage never rebases.

## Commands

| Command | What it does |
|---|---|
| `rco map` | Module map and imported-file signatures for an agent, as JSON; `--list`, `--search` and `--get` look nodes up in it |
| `rco replay` | Estimates rco's saving on your last code commits |
| `rco tree` | Prints the contract Trees of a commit |
| `rco forest` | Prints how the modules fit together |
| `rco diff` | Shows contract changes between two commits |
| `rco affected` | Lists the tests that can see a change |
| `rco check` | Checks a map or forest against the code |
| `rco update` | Publishes a commit to the store |
| `rco init` | Sets up `rco.toml`, a CI report job, hooks and agent instruction files |
| `rco live` | Checks the map against captured real outputs |
| `rco triage` | Gives a clean or structural hint per branch; never rebases |
| `rco notice` | Lists other branches that use this PR's changes |
| `rco plan` | Builds a merge plan across branches; never merges |
| `rco pin` | Pins files' contract |
| `rco drift` | Reports drift from the pins; never blocks |
| `rco metrics` | Token-efficiency numbers per pull request, and commits with no pack before them |

Options, exit codes and examples are in [docs/commands.md](docs/commands.md).

## Languages and repo types

| Status | Languages and repo types | Token savings (sha on each row of the matrix) |
|---|---|---|
| ✅ shipped in 0.1.8 | Python, SQL, JavaScript and TypeScript, Go, shell, PowerShell | Python 57.3% to 86.3%; TS/JS 77.4%; Go 83.4%; shell 0%; SQL and PowerShell not measured |
| 🟡 partial | Rust: 37 of 105 files resolved an import on the 0.1.8 run | ripgrep 10.8% at `8730f35` |
| 🔵 on `main`, not released | Java, C#, Kotlin, PHP, Ruby, CSS, Swift | Java 82.6%; C# 78.5% and 60.6%; PHP 62.4%; Ruby 38.7%; CSS-only 40.1% (the-mill CSS-only 0%); Swift Alamofire 56.6% at `14467c9`, not remeasured on current `main` |
| 🗓️ not in this ship | C and C++, COBOL | not measured |
| ⚪ fallback | Any other language: the file shows by path | not measured |
| ✅ repo types | Single package, monorepo, polyglot, submodules (skipped with a note), LFS (opaque), empty repo | not measured by type |

A language is partial when, on the repo measured, only a minority of files have an import edge and savings stay thin. Rust was 35% of files (37 of 105 on ripgrep) on the 0.1.8 run. JavaScript and TypeScript is shipped: 49% of `.ts` files (300 of 614 on vite) on that run, and 77.4% saved at `8730f35`.

Every number is from the [support matrix](docs/support-matrix.md), which says what each one is from. Current pack figures are in [the `8730f35` comparison](docs/baseline/main-8730f35-compare.md). The previous package is in [the 0.1.8 comparison](docs/baseline/v0.1.8-compare.md).

## How rco is built and maintained

- **Deterministic.** The same commit gives the same output. Trees are canonical JSON, golden tests compare the bytes of whole Maps, and rco needs no model or network to run, except tiktoken's one-time encoding download when the tokens extra is installed.
- A concept classifier was started. It is not part of the `rco` package and no command calls it.

  Reason TBD.

- **Tests and CI checks.** CI picks jobs by the paths a pull request changes. A pytest suite runs, a build of the wheel is installed and run, the model of the update protocol is checked with SPIN, and a strict hygiene check looks for personal identifiers and secrets. The other CI jobs only report.
- **One design for every language.** Each language is a package under `lang/` on a shared scanner, and a registry picks the algorithm by repo type and language. A test fails if any other module branches on a language name, and another fails if a module under `lang/` has no test file.
- **Measured, not asserted.** Savings come from `rco replay` on real history, with losses counted. Each new language lands with its own replay on a public repo, recorded in `docs/baseline/`.
- **Released from a tag.** Each release has a CHANGELOG entry. A `v*` tag must sit on `main`, and the release runs the tests, builds and smoke-tests the wheel, and publishes to PyPI by trusted publishing, with no stored token.

The process and the design behind it are in [docs/design/](docs/design/).

## Documentation

- [Commands](docs/commands.md) and the [support matrix](docs/support-matrix.md)
- [Architecture](docs/architecture.md)
- [Adopting rco](docs/guide/adopting-rco.md) and the [cloud agent guide](docs/guide/cloud-agents.md)
- Design: [concepts](docs/design/concepts.md), [defaults](docs/design/zero-config.md), [fingerprints](docs/design/fingerprints.md), [incremental update](docs/design/incremental-update.md), [output contract and events log](docs/design/output-contract.md), [secrets](docs/design/secrets.md), [storage backends](docs/design/storage-backends.md), [metrics](docs/design/metrics.md), [verification](docs/design/verification.md), [roadmap](docs/design/roadmap.md), [open questions](docs/design/open-questions.md), [merge planning](docs/design/merge-planning.md), [prior art](docs/design/prior-art.md), [process](docs/design/process.md)
- [Changelog](CHANGELOG.md)

## License

MIT. See [LICENSE](LICENSE).
