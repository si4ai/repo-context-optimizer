# repo-context-optimizer

`repo-context-optimizer` (`rco`) gives coding agents a token-dense map of any repository: extracting public signatures, tracking what a change touches, selecting affected tests, and flagging suspect code patterns locally with no LLM or API keys required. It reads git objects directly and pairs deterministic rules with fail-open shadow classifiers that log telemetry without changing output or exit codes.

Bugs and requests: https://github.com/si4ai/repo-context-optimizer/issues

## Agent quick reference

| Command | Default format | Exit codes | Primary use |
|---|---|---|---|
| `rco map --for FILE...` | Markdown (`--json`) | `0` ok, `2` usage | signatures of target files + imported symbols only |
| `rco map --get NAME` | JSON (`--format markdown`) | `0` ok, `2` usage | exact definition signature and path lookup |
| `rco diff [BASE [HEAD]]` | Markdown (`--json`) | `0` clean, `1` contract changes, `2` usage | public contract diff and callers |
| `rco tests [BASE [HEAD]] [--list]` | Markdown (`--json`) | `0` ok, `2` usage | affected tests for a change (`--passed` for CI caching) |
| `rco merge-check BRANCH...` | Markdown (`--json`) | `0` clean, `1` overlaps, `2` usage | cross-branch overlap check (`--order` for merge order) |
| `rco suspects [REV \| --diff]` | Markdown (`--json`) | `0` ok, `1` with `--strict` + findings, `2` usage | candidate security/hidden-code scan (11 signs) |
| `rco touch SYMBOL...` | Markdown (`--json`) | `0` ok, `2` usage | callers and tests referencing a symbol |
| `rco conform [check-ci] [--base REV] [--protocol NAME] [--tier pr\|release]` | Markdown, failures only (`--json`) | `0` clean, `1` conformance failure, tool error on an enforced protocol, manifest weakening, or a CI path filter that misses a watched file, `2` usage or invalid manifest | code-to-model conformance from a declarative `conformance.toml`; `spin` backend runs spin, gcc and pan with fixed argv; `tlc` backend runs TLC on a .tla model and its .cfg; static checks verify transition anchors, map enums, guards and state writes to anchored symbols, compare a syntax-normalized code fingerprint, require concurrency or fault tests paired with an enforced protocol, and flag writes to declared state stores outside anchored symbols (bypass allowlist entries need a reason and fail when stale); `check-ci` checks that CI path filters select every watched file |

## Classifiers

| Classifier | Model | Where it runs | Default mode | Shadow log path | Opt-out |
|---|---|---|---|---|---|
| `rco_suspects` | `v0004` (bundled JSON, recall profile) | `rco suspects` | `shadow` ON (fail-open, non-blocking) | `.rco/shadow/rco_suspects.jsonl` (if `.rco/` exists) else `$XDG_CACHE_HOME/rco/shadow/rco_suspects.jsonl` | `--classifier-mode off` or `RCO_SUSPECTS_CLASSIFIER_MODE=off` |
| `rco_concepts` | `v0002` CPU blend (CLI) / `v0001` (library), recall profile | `rco map --for` and `ConceptScorer.score` | `shadow` ON (fail-open, non-blocking) | `.rco/shadow/rco_concepts.jsonl` (if `.rco/` exists) else `$XDG_CACHE_HOME/rco/shadow/rco_concepts.jsonl` | `--classifier-mode off` or `RCO_CONCEPTS_CLASSIFIER_MODE=off` |

## CLI telemetry

Default ON: each CLI invocation appends one local JSONL event to `${XDG_STATE_HOME:-~/.local/state}/aed/telemetry.jsonl` (Windows: `%LOCALAPPDATA%\aed\telemetry.jsonl`, else `~\.local\state\aed\telemetry.jsonl`). No network transmission.

Set `AED_TELEMETRY_PATH=off` (also `0`, `false`, `none`) to disable, or `AED_TELEMETRY_PATH=<path>` to write elsewhere (first non-empty entry when separated by the OS path separator).
Write failures are silent and do not change stdout, stderr, or exit codes.

Event fields: `ts`, `tool`, `tool_version`, `cmd`, `exit_code`, `duration_ms`, `shown_bytes`, `raw_bytes`, `agent`, `host`.
The command field contains only the command name, never its arguments. The agent field is `AED_AGENT`, else `MILL_DESK`, else empty.

## Install

```
pip install repo-context-optimizer
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
pip install "repo-context-optimizer[concepts]" # optional: library-only concept scoring (rco.concepts) via hybrid-classifier
```

Needs Python 3.12 or newer.
No network is needed, except tiktoken's one-time encoding download when the tokens extra is installed.

## Languages

Works on Python, JS/TS, Go, Java, C#, Kotlin, PHP, Ruby, Swift, CSS, SQL, shell, PowerShell, Docker (Dockerfiles and Compose files), C and C++, COBOL, Terraform and OpenTofu, Protocol Buffers, GraphQL, Python stub files, Vue, Svelte and Astro components, and Rust. You install it with pip, but it reads any repo.

## Examples
Five tasks, each with the command, a trimmed excerpt of its real output, and the measured comparison from the same run. `rco` writes the measured line to stderr. Exit 1 on `diff` and `merge-check` means findings, not an error.

### 1. Before editing a file: `rco map --for` instead of reading it
Task: see what `src/rco/ci/plan.py` defines before changing it. This repo at `2d68c71`.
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
stderr: `rco: map 1.1k tok vs 5.2k (1 files)`
Why: the outline of the file's own definitions is 1.1k tokens, against 5.2k tokens for reading the file. The whole printed report is larger (33,880 bytes, versus 20,172 bytes for the file) because it also outlines the files this one imports; the JSON `parts` field holds the file's own nodes.

### 2. Looking up a name: `rco map --get` instead of grep
Task: find where `merge_check` is defined and what it takes. This repo at `2d68c71`.
```
rco map --get merge_check --format markdown
```
```
- function merge_check (repo: Path, branches: Sequence[str], onto: str | None=None, base: str | None=None, head: str | None=None, progress: str='rco merge-check') -> MergeCheckReport  (src/rco/ci/triage.py)
```
Why: one line, 207 bytes, with the signature and the file. `git grep -n "def merge_check\b" -- '*.py'` finds the definition too but not its full signature (103 bytes for the one line; without `-- '*.py'` it also matches this README line). `git grep -n "merge_check" -- '*.py'` returns 26 matching lines, 2,514 bytes, most of them calls and tests.

### 3. Reviewing a change: `rco diff`
Task: see what the commit `c616d21` changed that other code can see. This repo, `da5d7b2..c616d21`.
```
rco diff da5d7b2 c616d21 --format markdown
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
Why: the report lists the 4 public changes with their callers in 706 bytes. `git diff` of the same commits is 13,699 bytes across 5 files, and a reader has to pick out which lines are public changes.

### 4. Testing a change: `rco tests --list`, and `--passed` in CI
Task: pick the tests to run for commit `c616d21`. This repo, `da5d7b2..c616d21`.
```
rco tests da5d7b2 c616d21 --list
```
```
tests/ci/affected/test_affected.py::test_a_file_base_and_head_share_is_read_and_parsed_once
tests/ci/affected/test_affected.py::test_a_name_two_files_share_needs_the_directory_too
...
```
stderr: `rco: tests 77/267`
Why: 77 of the 267 test files are selected (437 pytest node IDs), so a change does not run the whole suite. In CI, `rco tests --record --full` prints a record of a tree that passed. Given that record for the same tree, `rco tests HEAD --passed RECORD --list` selects nothing: `rco: tests 0/267`.

### 5. Planning merges: `rco merge-check --order`
Task: four open branches `pr-a` to `pr-d` on redis at `15d1944` (remeasure task S6-redis): which pairs conflict, and in what order to merge.
```
rco merge-check --order pr-a pr-b pr-c pr-d --onto HEAD --format markdown
```
```
## Merge order
1. `pr-c`, `pr-d`, `pr-a`, `pr-b`

... these need a rebase after the branches before them merge: `pr-b`.
## Summary
4 branches, 12 ordered pairs, 2 pairs with text conflicts.
- `pr-b` against `pr-a`: 1 conflicting file
- `pr-a` against `pr-b`: 1 conflicting file
```
Why: one command (exit 1, the findings code) gives the order, the branch that needs a rebase, and the conflicting pair. Without it, `git merge-tree` has to be run once per pair: 6 calls for 4 branches, and it reports text conflicts only, not an order.

## Output format: Markdown for agent-read commands, JSON for slicing

Commands whose output a script slices print JSON by default (`--format json`), one object with named fields, so an agent reads only the fields it needs (`parts`, a signature, a line range) and skips the rest. `--format markdown` renders the same object. When an agent needs the entire context, Markdown is the smaller output: on this repo at `2d68c71`, `rco map --for src/rco/ci/plan.py` prints 68,054 bytes of JSON (20,770 tokens) and 33,880 bytes of Markdown (9,777 tokens); `rco forest` prints 75,673 bytes of JSON and 24,003 bytes of Markdown. `rco map --preload` prints a short Markdown summary of counts by default. The default follows who reads the output: `rco tree` (whole and `--for`), `rco forest`, `rco diff`, `rco merge-check`, `rco suspects`, `rco init`, `rco touch SYMBOL...`, `rco map --for FILE...`, `rco map --doc-sync` and `rco tests` (a compact paged summary, card 1682), which an agent reads whole, print compact Markdown by default; outputs meant for slicing by field or for scripts (`rco verify`, `rco baseline`, `rco fingerprint`, the whole-repo `rco map`, `rco map --list/--search/--get/--clear/--doc-refs`, and `rco mcp`, which speaks MCP JSON-RPC) stay JSON by default. `--format json`, `--format markdown` or `--format md` overrides the default either way, and so do the shorthands `--json` and `--md` on every report command. `--md` with `--json`, or either shorthand with a `--format` that names the other format, is a usage error (exit 2).

Two things set rco apart from grep, ctags and other search tools:

- **Token density: the agent reads only the fields it needs.** rco answers with a JSON object, so an agent takes `parts`, a signature or a line range and skips the rest. The map may hold more than a task needs, which is safer than holding too little and scanning again. grep and similar tools print lines, and an agent reads that output top to bottom, then often searches again.
- **The measure is tokens to finish a task, not the size of one command's output.** A short grep output that leads to rereading files and more searches can cost more in the end. rco is judged by the tokens an agent spends to complete a task with it and without it: [the proof](docs/proof.md#the-proof-tokens-to-finish-a-task).

## Using rco with an agent

Paste this block into the agent's instructions (AGENTS.md and similar files), or run `rco init --agents` to write it. More on setup: [adopting rco](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/adopting-rco.md).

```
- Test a change: pytest $(rco tests BASE HEAD --list) instead of the full suite.
- Review a change: rco diff BASE HEAD before a raw git diff.
- Before opening a file: rco map --for FILE (Markdown by default).
```

### If you are an agent

## rco: look up the map before the code
- Start with the help text (`--help`) of `rco`, or of one command such as `rco map`: each ends with when to use it, examples, defaults and the output rule. A usage error adds one JSON line on stderr with the valid options, the closest match and an example fix.
- Run `rco map --preload` once per checkout.
- Find code: `rco map --for FILE...` (Markdown by default) before you read it, or `rco map --get NAME` (`--search REGEX`, `--list [KIND|PATH]`). Do not read files top to bottom; open only the part you looked up.
- If `built.behind` is not 0, run `rco map --preload` and map again; read files in `built.differs` directly.
- Get oriented: `rco tree --for PATH` for a module's public contracts; `rco forest` for the repo.
- Review a change: `rco diff BASE HEAD` for contract changes; `--stale-docs` lists docs naming a changed contract.
- Test a change: `pytest $(rco tests BASE HEAD --list)` instead of the full suite (`--worktree`: uncommitted edits).
  By default that is the direct set: only the tests that directly reach the change. Add `--cautious` (or `cautious = true` under `[tests]` in `rco.toml`) when nothing runs the full suite later; it widens wherever rco is unsure. [How selection can miss a failure](docs/guide/test-selection.md) lists every way, with what catches each.
- Test one OS: `rco tests --os windows --list` (or `macos`, `linux`) keeps only the tests that matter on that OS; add `BASE HEAD` to intersect with a change, `--explain` for reasons ([OS test selection](docs/guide/os-test-selection.md)).
- Plan fix: `rco touch SYMBOL...` (callers, files, tests) before a diff exists.
- Plan merges: `rco merge-check BRANCH --onto TARGET`; `--order B1 B2 ...` for the merge order of several branches.
- Check doc sync: `rco map --doc-sync` for bidirectional docs <-> code checks across trees and forest (`--diff [BASE]` and `--strict` for PR gates; Markdown by default; `--doc-refs` for JSON exact-name refs).
- Check for risky lines: `rco suspects` (`--diff`: only what a change adds).
- After a compaction, rerun `rco map --for FILE...` (Markdown by default) instead of rereading the files.
- Only when the task opens or updates a PR, paste one measured line into the PR body, copied from the command output, for example `rco: map 4.1k tok vs 38k (12 files) | tests 14/212 | merge-check 0 overlaps`. With no PR, or when the line would count 0 files, paste nothing.

## CI savings

`rco tests --passed RECORD` skips tests that already passed on the same tree: given the record of a tree that passed, it selects nothing when HEAD's tree is that tree, and otherwise only the tests for what changed since the nearest recorded tree. `rco init --ci-tests` writes the workflow (`.github/workflows/rco-tests.yml`). The measured example is below.

**CI runs only the tests that matter, and never reruns tests that already passed on the same code.** `rco tests` picks the tests a change can reach; with `--passed` it picks nothing when the tree under test already passed, and only the tests for what changed since when it did not. It keys on the git tree, so squash, rebase and merge commits, a merge queue, and the push after a merge all get it. On this repo, PR #190's merge-queue run ran 934 tests in 4m45s after its pull request had passed them; its base had moved 6 files since, and with the pull request's record `rco tests --passed` selects 48 test files (197 test IDs) for that run. `rco init --ci-tests` writes the workflow. Setting rco up for a team repo: [adopting rco](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/adopting-rco.md), then [GitHub setup](docs/github-setup.md).

## 30-second start

```
pip install "repo-context-optimizer[tokens]"   # tiktoken adds real token counts
cd your-repo
rco baseline                    # does it help on your repo? estimates your last 10 code commits
rco baseline --grep             # the same commits, estimated for grep plus ctags
rco map --for src/cli.py        # what an agent looks up before editing src/cli.py
rco init --agents               # point AGENTS.md and similar files at `rco map`
rco mcp                         # serve map --for, touch, tests, suspects and doc-sync as MCP tools
```

## Token ceiling

`rco map` and `rco diff` accept `--max-tokens N`. When the rendered report is over N tokens, the command prints compact `path:line` pointers instead: Markdown, or JSON when the report is JSON (`--format md|json`). The default is `[output] max_tokens` in `rco.toml`; with neither set, output is unchanged. `--max-tokens 0` disables the cap.

## Commands

Every command and flag, what it does and what it is for, and `rco suspects` (lines worth a second look): [docs/readme-commands.md](docs/readme-commands.md). Exit codes, JSON fields and examples: [docs/commands.md](docs/commands.md).

## `rco suspects`: lines worth a second look

What it lists, what it cannot find, and how well it works: [docs/readme-commands.md](docs/readme-commands.md#rco-suspects-lines-worth-a-second-look).

## Classifiers

Three hybrid-classifier candidates run in shadow mode (stage 1 of the classifier rollout: shadow, then active, then default). In shadow mode a candidate scores beside the current decision and logs its prediction; it never changes what rco returns.

- `rco_suspects`: shadow mode, active candidate `v0004`, checked in as pure JSON under `src/rco/models/rco_suspects/v0004/`. It runs inside `rco suspects` by default (`--classifier-mode shadow`; pass `off` to opt out), and appends one JSON line per run to `.rco/shadow/rco_suspects.jsonl` when `.rco/` exists, otherwise `$XDG_CACHE_HOME/rco/shadow/rco_suspects.jsonl` (or `~/.cache/rco/shadow/rco_suspects.jsonl` when `XDG_CACHE_HOME` is unset). Scoring uses the standard library only, so core rco stays dependency-free. It is recall-biased: a missed genuine suspect (false negative) is worse than an extra sample to read (false positive), so it decides with its recall profile. It does not alter live `rco suspects` output yet. Promotion gate: it must match or beat the deterministic `rco suspects` on `si4ai/rco-suspects-eval`.
- `rco_concepts`: shadow mode, candidate `v0002` (cycle 10 CPU blend: 0.75 * cycle 9 hash-projection head + 0.25 * structured item-vs-label pair head), checked in as pure JSON under `src/rco/models/rco_concepts/v0002/`. It runs on `rco map --for` when shadow mode is on (`--classifier-mode shadow` or `RCO_CONCEPTS_CLASSIFIER_MODE=shadow`; default shadow) and logs one JSON line for the `--for` query and one per candidate file to `.rco/shadow/rco_concepts.jsonl` under the repo when `.rco/` exists, otherwise `$XDG_CACHE_HOME/rco/shadow/rco_concepts.jsonl` (or `~/.cache/rco/shadow/rco_concepts.jsonl` when `XDG_CACHE_HOME` is unset), or `--shadow-log FILE`, or `RCO_CONCEPTS_SHADOW_LOG`. Scoring uses the standard library only, with no encoder download and no judge. `RCO_CONCEPTS_SHADOW_MODEL` can name another cycle 10 bundle or a v0001 bundle; a missing or unreadable model skips shadow scoring with one stderr note. It is recall-biased and decides with its recall profile (band 0.30 to 0.35, gray labels accepted). Held-out recall micro F1 is 0.5255 (precision 0.5026, recall 0.5505), against 0.4836 for cycle 9. It does not alter live results.
- `rco_concepts`: shadow mode, candidate `v0001` (hc 0.2.1 native: BAAI/bge-base-en-v1.5 sentence embeddings, 768 dims, linear logistic head), checked in as pure JSON under `src/rco/models/rco_concepts/v0001/`. It needs no external `overlay_spec.json`. It runs on `rco.concepts.ConceptScorer.score` when shadow mode is on (`shadow_mode="shadow"` or `RCO_CONCEPTS_CLASSIFIER_MODE=shadow`; default shadow). `rco map --for` also uses v0001 when `RCO_CONCEPTS_SHADOW_MODEL` points to its directory. The encoder weights (about 438 MB) are not bundled: they load only from the local encoder cache through the optional `sentence-transformers` package, and when either is absent the shadow scoring is skipped with one stderr note. It is recall-biased: a missed concept hides files an agent needs, while an extra candidate is cheap to skim, so it decides with its recall profile (band 0.35 to 0.55, gray labels accepted). Held-out recall micro F1 is 0.4698 (precision 0.5852, recall 0.3924), against 0.4234 for the previous external candidate. It does not alter live results.

## Languages: details

Per language: what the map holds, which imports become edges, which files count as tests, what a `--passed` record tells apart, and measured savings: [docs/languages.md](docs/languages.md).

## Commands by language

What each command supports per language, and contract parity: [docs/languages.md](docs/languages.md#commands-by-language).

## Work in progress

Three capabilities ship in 0.3.0 as work in progress. They work and are tested, but they will take more iterations before their answers can be trusted on their own:

- the concept classifier (search by meaning over prose),
- doc sync: `rco diff --stale-docs`, `rco map --doc-refs`, and the module-level architecture view,
- `rco suspects` (lines worth a second look for malicious code).

Known gaps found by the 0.2.4 remeasure (card 1497), as of 0.2.5:

- Fixed in 0.2.5: `rco map --doc-refs` was silent on a planned ripgrep flag rename (`--max-columns-preview`): it reports flags the docs name that a command lacks, not where a flag is mentioned, and a Rust CLI that declares flags through its own trait (ripgrep's `name_long()`) yields no flag contracts (card 1544).
- `rco diff` lists public contracts only, in every language: an added or removed private method (a Ruby method under `private`, a Python `_name`) shows only in the body-only line, which says to read `git diff` for that file. Listing private names is a design change, not a fix, so it is not in 0.2.4 (card 1538).
- Fixed in 0.3.0: `rco tests --list` on Django (task S4-dj) selects the direct set by default: 2 of 641 test files for the measured change, and it includes `template_tests.filter_tests.test_slugify` without `--cautious`. The 0.2.4 remeasure saw 19 of 641 and missed that test, which reaches the change only through an import chain; 0.3.0 recognizes test classes on bases such as Django's `SimpleTestCase`, follows aliased imports, and stops a directory walk from spreading a shared method name (card 1546).
- `rco map --for` on a large file used to print a lot: 72,357 bytes of markdown for vite's `packages/vite/src/node/server/hmr.ts`. Since 0.3.3 it outlines only the imported symbols the `--for` files name, and its Forest holds the owning modules and the modules of the imported files. rco writes it to stdout and writes nothing outside the checkout except its local CLI telemetry and its facts cache (`$XDG_CACHE_HOME/rco/facts.db`, else `~/.cache/rco/facts.db`); an agent harness that spills long output to a file can hide it. Narrow it with `rco map --get NAME` (card 1564).

## Measured with agents: the 0.2.4 remeasure

Cold coding agents on 16 tasks, with and without rco: [docs/proof.md](docs/proof.md#measured-with-agents-the-024-remeasure).

## The proof: tokens to finish a task

Five modeled tasks, tokens with rco against grep or git: [docs/proof.md](docs/proof.md#the-proof-tokens-to-finish-a-task).

## How rco is built

The layers, from the commands down to the shared base: [docs/proof.md](docs/proof.md#how-rco-is-built).

## Documentation and license

[Commands](docs/commands.md), [tunable filters](docs/design/filters.md), [support matrix](docs/support-matrix.md), [architecture](docs/architecture.md), [adopting rco](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/adopting-rco.md), [GitHub setup](docs/github-setup.md), [cloud agents](docs/guide/cloud-agents.md), [changelog](CHANGELOG.md). Apache-2.0; see [LICENSE](LICENSE).

Licensed under the Apache License, Version 2.0 as of 0.4.0 to provide an explicit patent grant for smoother enterprise adoption. Earlier releases remain under the MIT License.
