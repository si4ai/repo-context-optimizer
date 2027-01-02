# repo-context-optimizer

`repo-context-optimizer` (`rco`) helps coding agents save tokens when understanding a repository. Instead of reading whole files or running repeated grep loops, agents pull compact public signatures, contract diffs, affected test lists, and merge-overlap plans directly from git objects with no LLM or API keys required.

## Supported languages

`rco` is multi-language (installed with pip, reads any repo): Python, JS/TS, Go, Java, C#, Kotlin, PHP, Ruby, Swift, CSS, SQL, shell, PowerShell, Docker (Dockerfiles and Compose files), C and C++, COBOL, Terraform and OpenTofu, Protocol Buffers, GraphQL, Python stub files (`.pyi`), Vue, Svelte and Astro components, and Rust.

Per-language extraction details and command support: [docs/languages.md](docs/languages.md) and [docs/languages.md#commands-by-language](docs/languages.md#commands-by-language).

Bugs and requests: https://github.com/si4ai/repo-context-optimizer/issues

## Install

```
pip install repo-context-optimizer
pip install "repo-context-optimizer[tokens]"   # tiktoken adds exact token counts
pip install "repo-context-optimizer[concepts]" # optional: library-only concept scoring (rco.concepts)
```

Requires Python 3.12+. Runs offline (except tiktoken's one-time encoding download when the `tokens` extra is installed).

## Token-saving examples

Each command writes a compact measured summary line to stderr. Exit `1` on `diff`, `merge-check`, `suspects --strict`, and `conform` means findings, not a crash.

### 1. Understand a file before editing: `rco map --for`

```
rco map --for src/rco/ci/plan.py
```
```
## Own files (`parts`: the --for files' nodes; look these up instead of reading the file)
  class Plan
    def exit_code(self) -> Exit
    def to_markdown(self) -> str
    order: tuple[tuple[str, ...], ...]
  def plan(repo: Path, branches: Sequence[str], base: str | None=None, ...) -> Plan
```
stderr: `rco: map 1.1k tok vs 5.2k (1 files)` -- outlines the file's own definitions and only the imported symbols it references, instead of reading the full file.

### 2. Look up a symbol without grep noise: `rco map --get`

```
rco map --get merge_check --format markdown
```
```
- function merge_check (repo: Path, branches: Sequence[str], onto: str | None=None, base: str | None=None, head: str | None=None, progress: str='rco merge-check') -> MergeCheckReport  (src/rco/ci/triage.py)
```
One line (207 bytes) with exact signature and file path, versus 26 grep lines (2,514 bytes) of calls and tests.

### 3. Review public contract changes: `rco diff`

```
rco diff BASE HEAD --format markdown
```
```
4 contract change(s), 0 doc-only; 1 of the contract changes are test symbols

## src/rco/ci/plan.py
- ADDED constant `CAP`
  - after: `[value=10]`
  - callers: src/rco/ci/plan.py:112, src/rco/ci/plan.py:115, src/rco/ci/plan.py:120, src/rco/ci/plan.py:199
- ADDED field `Plan.detail`
## src/rco/commands/reports.py
- ADDED flag `rco merge-check --detail`
```
706 bytes with callers, versus a 13,699-byte raw `git diff` across 5 files.

### 4. Run only affected tests: `rco tests --list` and `--passed`

```
rco tests BASE HEAD --list
```
stderr: `rco: tests 77/267` -- selects only tests reachable from the change. In CI, pass a previous passing record (`rco tests --record --full`) to `rco tests HEAD --passed RECORD --list` to skip unchanged trees (`0/267`) across squash, rebase, merge-queue, and post-merge runs. Use `rco tests --os windows|macos|linux --list` for OS-scoped selection ([docs/guide/os-test-selection.md](docs/guide/os-test-selection.md)).

### 5. Plan multi-branch merges: `rco merge-check --order`

```
rco merge-check --order pr-a pr-b pr-c pr-d --onto HEAD --format markdown
```
```
## Merge order
1. `pr-c`, `pr-d`, `pr-a`, `pr-b`

... these need a rebase after the branches before them merge: `pr-b`.
## Summary
4 branches, 12 ordered pairs, 2 pairs with text conflicts.
```
One command computes merge order, rebase needs, and conflicting pairs instead of pairwise `git merge-tree` calls.

## Agent quick reference

| Command | Default format | Exit codes | Primary use |
|---|---|---|---|
| `rco map --for FILE...` | Markdown (`--json`) | `0` ok, `2` usage | signatures of target files + referenced imported symbols |
| `rco map --get NAME` | JSON (`--md`) | `0` ok, `2` usage | exact definition signature and path lookup (`--search`, `--list`) |
| `rco map --doc-sync` | Markdown (`--json`) | `0` ok, `1` with `--strict` + drift, `2` usage | bidirectional docs <-> code sync check (`--doc-refs` for JSON refs) |
| `rco tree --for PATH` / `rco forest` | Markdown (`--json`) | `0` ok, `2` usage | module public contracts / repo-wide architecture view |
| `rco diff [BASE [HEAD]]` | Markdown (`--json`) | `0` clean, `1` contract changes, `2` usage | public contract diff, callers, and `--stale-docs` |
| `rco tests [BASE [HEAD]] [--list]` | Markdown (`--json`) | `0` ok, `2` usage | affected tests (`--worktree`, `--cautious`, `--passed`, `--os`) |
| `rco touch SYMBOL...` | Markdown (`--json`) | `0` ok, `2` usage | callers, files, and tests referencing a symbol before editing |
| `rco merge-check BRANCH...` | Markdown (`--json`) | `0` clean, `1` overlaps, `2` usage | cross-branch overlap check (`--order` for merge order) |
| `rco suspects [REV \| --diff]` | Markdown (`--json`) | `0` ok, `1` with `--strict` + findings, `2` usage | candidate security/hidden-code scan (11 deterministic signs) |
| `rco conform [check-ci\|replay] [--base REV] [--protocol NAME] [--tier pr\|release]` | Markdown, failures only (`--json`) | `0` clean, `1` conformance/trace/contract/CI failure or weakening, `2` usage/invalid manifest | declarative code-to-model conformance (`spin` with `ltl`/`cc_defines`/`fairness`/`non_progress`/`assertions_only`/`memory_gib`, `tlc`, zero-install `spec_table`), static mapping & bypass scan, runtime JSONL trace replay & edge coverage, cross-repo contracts, and fail-closed `check-ci` path-filter verification |
| `rco baseline [--grep]` / `rco init` / `rco mcp` | JSON / Markdown / JSON-RPC | `0` ok, `2` usage | estimate repo token savings, wire AGENTS.md / CI workflows, or serve MCP tools |

### Output defaults and token ceiling

- Commands an agent reads whole default to compact Markdown; commands meant for programmatic slicing default to JSON. Every report command accepts `--json`, `--md`, or `--format json|markdown`.
- `rco map` and `rco diff` accept `--max-tokens N` (or `[output] max_tokens` in `rco.toml`; `0` disables) to fall back to compact `path:line` pointers when rendered output exceeds the budget.
- Every command's `--help` lists its defaults, flags, and examples; usage errors emit a single JSON repair hint line on stderr.

### Quick agent setup

Run `rco init --agents` (or paste into `AGENTS.md`):

```
- Test a change: pytest $(rco tests BASE HEAD --list) instead of the full suite.
- Review a change: rco diff BASE HEAD before a raw git diff.
- Before opening a file: rco map --for FILE (Markdown by default).
```

## Experimental

These capabilities work and are tested, and continue to evolve as dogfood data comes in:

- **Concept scoring (`rco.concepts` / `rco map --for`)** -- **why it is useful:** lets agents locate relevant files by meaning across prose and symbol names when they do not know the exact identifier to grep for, cutting blind repo scans.
- **`rco suspects`** -- **why it is useful:** flags candidate risky, obfuscated, or hidden-code patterns locally across a repo or diff (`--diff`), giving agents and reviewers a fast second-look gate before trusting unfamiliar code.
- **`rco conform`** -- **why it is useful:** checks that implementation code, runtime JSONL traces, and cross-repo contracts stay inside a declarative protocol specification (`conformance.toml`), supporting `spin`, `tlc`, and a zero-install YAML/JSON `spec_table` backend so state-machine drift, unmapped state writes, and contract skew fail before merge.

## Classifiers

All bundled classifiers run in fail-open **shadow mode** by default: they log JSONL predictions for evaluation and never alter live output, exit codes, or CI skip decisions.

| Classifier | Model | Where it runs | Default mode | Shadow log path | Opt-out |
|---|---|---|---|---|---|
| `rco_suspects` | `v0004` (bundled JSON, recall profile) | `rco suspects` | `shadow` ON | `.rco/shadow/rco_suspects.jsonl` (if `.rco/` exists) else `$XDG_CACHE_HOME/rco/shadow/rco_suspects.jsonl` | `--classifier-mode off` or `RCO_SUSPECTS_CLASSIFIER_MODE=off` |
| `rco_concepts` | `v0002` CPU blend (CLI) / `v0001` (library), recall profile | `rco map --for` and `ConceptScorer.score` | `shadow` ON | `.rco/shadow/rco_concepts.jsonl` (if `.rco/` exists) else `$XDG_CACHE_HOME/rco/shadow/rco_concepts.jsonl` | `--classifier-mode off` or `RCO_CONCEPTS_CLASSIFIER_MODE=off` |
| `rco_conform_advisory` | high-precision 3-way (`accept\|reject\|grey`) | `rco conform` (invariant contradictions & unmapped-write mapping hints) | `shadow` ON | `.rco/shadow/rco_conform_advisory.jsonl` (if `.rco/` exists) else `$XDG_CACHE_HOME/rco/shadow/rco_conform_advisory.jsonl` | `--classifier-mode off` or `RCO_CONFORM_CLASSIFIER_MODE=off` |

## CLI telemetry

Default ON: each CLI invocation appends one local JSONL event to `${XDG_STATE_HOME:-~/.local/state}/aed/telemetry.jsonl` (Windows: `%LOCALAPPDATA%\aed\telemetry.jsonl`, else `~\.local\state\aed\telemetry.jsonl`). No network transmission.

Set `AED_TELEMETRY_PATH=off` (also `0`, `false`, `none`) to disable, or `AED_TELEMETRY_PATH=<path>` to write elsewhere. Write failures are silent and never change stdout, stderr, or exit codes.

Event fields: `ts`, `tool`, `tool_version`, `cmd`, `exit_code`, `duration_ms`, `shown_bytes`, `raw_bytes`, `agent`, `host`.

## Documentation and license

- Command reference: [docs/readme-commands.md](docs/readme-commands.md), [docs/commands.md](docs/commands.md)
- Languages & support matrix: [docs/languages.md](docs/languages.md), [docs/support-matrix.md](docs/support-matrix.md)
- Architecture & filters: [docs/architecture.md](docs/architecture.md), [docs/design/filters.md](docs/design/filters.md)
- Benchmarks & proof: [docs/proof.md](docs/proof.md)
- Guides & CI setup: [adopting rco](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/adopting-rco.md), [docs/guide/test-selection.md](docs/guide/test-selection.md), [docs/guide/os-test-selection.md](docs/guide/os-test-selection.md), [docs/github-setup.md](docs/github-setup.md), [docs/guide/cloud-agents.md](docs/guide/cloud-agents.md)
- Release history: [CHANGELOG.md](CHANGELOG.md)
- License: Apache-2.0 ([LICENSE](LICENSE))
