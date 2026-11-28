# repo-context-optimizer

`rco` tells a coding agent which files to read first for a change, and shows it the contracts of the files they import, so it spends fewer tokens finding its way around a repo. No model, no keys, no network.

```
pip install repo-context-optimizer   # installs the `rco` command
```

### If you are an agent

Run `rco pack --for <files you will touch>`.
Read the pack.
Open raw files only on demand.

## What it saves, and where it loses

Measured with `rco replay` on rco 0.1.8, over real commits. The estimate is what an agent would read with rco versus without it. It is not a test of an agent.

- **Our repos save 45% to 65% of tokens** (45.5%, 64.0% and 64.9% on three repos, 417 commits). **On the commits measured, rco never cost more than reading the files directly: 0 losses on 477 commits** (our three repos plus 60 commits on six outside repos).
- **It ties aider's repo map and a ctags outline at the same size.** On commits where rco sends a pack, all three save within 1 to 3 points of each other. A compact outline is what saves the tokens, so the saving alone does not set rco apart.
- **It loses on wide modules.** At the same size, aider's map covers more of the imported files on the-mill (3260 vs 2637 of 5353) and on transformers (106 vs 29 of 234).
- **It loses to grep on call sites.** When a public signature changes, rco's pack held 16 of 242 call sites on the-mill. A grep for the changed names found 97.
- **It is slower on big repos:** 6 seconds a pack on the-mill, 17 on django and 73 on transformers, against 2.5, 5 and 36 for aider's map at the same budget.
- **Not measured: whether an agent does its task better.** That needs the same task run with and without rco, and it has not been run.

By language and repo type, with what each number is from, see the [support matrix](docs/support-matrix.md).

## 30-second start

```
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
cd your-repo

rco replay                      # does it help on your repo? replays your last 10 code commits
rco pack --for src/cli.py       # what an agent reads before editing src/cli.py
rco init --agents               # point AGENTS.md and similar files at `rco pack`
```

`rco replay` needs no setup and no agent, and it says so plainly when rco does not win. `rco pack --for` prints the owning modules, the signatures of the files your files import, and a one-line mention of their neighbors, within a token budget (12000 by default). When your files import nothing worth outlining, it says to read them directly.

## How it works

```mermaid
flowchart TB
    A["16 commands<br/>core, measure, ci"] --> B["Map layer<br/>build, forest, refs"]
    B --> C["File graph<br/>imports, edges"]
    C --> D["Language registry"]
    D --> E["lang/ specs on a shared engine<br/>Python and SQL have their own extractors"]
    E --> F["Shared base<br/>gitread, canon, model, output"]
```

*As of restructure step 1, PR 119.* Code computes everything: Trees (the signatures of each file), the import graph and the Forest (how modules fit together). A pack is built from those. The full layer diagram and the module behind each command are in [docs/architecture.md](docs/architecture.md).

## Commands

| Command | What it does |
|---|---|
| `rco pack` | Module map and imported-file signatures for an agent, within a token budget |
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

| Status | Languages and repo types | Savings measured with 0.1.8 |
|---|---|---|
| ✅ shipped | Python, SQL, JavaScript and TypeScript, Go, shell, PowerShell | Python 58.8% to 86.8%, TS/JS 77.8%, Go 83.4% (26.1% without importers), shell 0% |
| 🟡 partial | Rust: 37 of 105 files resolve an import | ripgrep 10.4% |
| 🔵 on `main`, not released | Java, C#, Kotlin, PHP | not measured in the comparison |
| 🗓️ planned | Ruby, Swift, C and C++, CSS, COBOL | not measured |
| ⚪ fallback | Any other language: the file shows by path | none |
| ✅ repo types | Single package, monorepo, polyglot, submodules (skipped with a note), LFS (opaque), empty repo | not measured by type |

Every number is from the [support matrix](docs/support-matrix.md), which says what each one is from.

## How rco is built and maintained

- **Deterministic.** The same commit gives the same output. Trees are canonical JSON, golden tests compare the bytes of whole Maps, and rco needs no model or network to run.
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
