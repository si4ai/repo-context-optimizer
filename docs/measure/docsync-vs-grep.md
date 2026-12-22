# doc sync against grep (card 1499)

Does doc-link output beat grep for agents? Card 1499 asks for two outputs: a scenario 7 table
(tokens, success and wall time per arm, with a verdict of better, equal or worse than grep), and
the share of doc sections and contracts with no exact link, per language. Measured on 2026-12-21
(PT) with `rco 0.3.6` (the installed release; release/0.3.7 at `8f200c8`
changes no doc-link code since 0.3.6).

## Scenario 7 table

The scenario 7 tasks, prompts and frozen keys are in the [agent remeasure kit](agent-remeasure/):
S7-rg (ripgrep, Rust: list every place that tells a user about `--max-columns-preview`) and
S7-vite (vite, TS: which docs the `topic` commit made stale).

| task | repo | arm | runs | success | tokens_total median (min-max) | wall_s median (min-max) |
|---|---|---|---|---|---|---|
| S7-rg | ripgrep | grep and normal tools | 0 | not run | not run | not run |
| S7-rg | ripgrep | doc-link output | 0 | not run | not run | not run |
| S7-vite | vite | grep and normal tools | 0 | not run | not run | not run |
| S7-vite | vite | doc-link output | 0 | not run | not run | not run |

No verdict yet. The card requires at least 3 cold agent runs per cell, through tw, scored on
platform token counts. No such run has been made for this card, so no verdict of better, equal or
worse than grep is recorded. Tool output sizes are not agent tokens and are not reported as
tokens.

### What the doc-link commands return on the two tasks (tool output, not an agent run)

These runs show whether the output holds the key lines. They do not measure tokens, success or
wall time of an agent.

| task | command | key lines listed | other lines listed | grep baseline |
|---|---|---|---|---|
| S7-rg | `rco map --doc-refs --format json`, entry `--max-columns-preview` | `GUIDE.md:569`, `rg.zsh:200`, `rg.zsh:201`, `rg.zsh:202` | `CHANGELOG.md:881` (the key's `leave` line) | `rg -n 'columns.preview or columns_preview'`: 49 lines, 3,845 characters, code and tests included |
| S7-vite | `rco diff 7d0c054f topic --stale-docs --format md` | `server-options.md:288`, `:293`, and the span `:297-306` covering `:302` | none | `git grep -n -e ssrFiles -e warmup` over docs: 18 lines |

For a named flag or field, the doc-link output already lists the key lines and leaves out code
and tests, which grep leaves to the reader. That fits the card's note that exact-name linking may
save little on named flags, and it is not an agent measurement.

## Share with no exact link, per language

Command: `rco map --doc-refs --format json` at each pinned sha of the 14 repositories in
[tasks.md](agent-remeasure/tasks.md), field `coverage`. Run on 2026-12-21 (PT) with `rco 0.3.6`.
"No exact link" is `total - linked` over `total`.

### public contracts

Contracts are summed over the 14 repositories by the language `--doc-refs` reports.

| language | linked / total | no exact link |
|---|---|---|
| c | 130 / 6,971 | 98.1% |
| csharp | 10 / 5,906 | 99.8% |
| docker | 0 / 28 | 100.0% |
| go | 160 / 6,935 | 97.7% |
| java | 0 / 13,182 | 100.0% |
| js | 217 / 1,597 | 86.4% |
| kotlin | 220 / 5,338 | 95.9% |
| php | 7 / 15,290 | 100.0% |
| proto | 0 / 15 | 100.0% |
| python | 3,627 / 51,337 | 92.9% |
| ruby | 0 / 3,896 | 100.0% |
| rust | 19 / 2,184 | 99.1% |
| sfc | 0 / 9 | 100.0% |
| sh | 1 / 329 | 99.7% |
| swift | 10 / 633 | 98.4% |
| all | 4,401 / 113,650 | 96.1% |

### doc sections

`--doc-refs` counts doc sections per repository, not per language, so each repository's sections
are listed with its main language.

| repo | main language | sha | linked / total | no exact link |
|---|---|---|---|---|
| django | python | `c896b3e536` | 0 / 10 | 100.0% |
| transformers | python | `e5bbd1d6fe` | 3,591 / 14,348 | 75.0% |
| vite | js | `7d0c054f41` | 159 / 760 | 79.1% |
| cli | go | `aec3808914` | 99 / 324 | 69.4% |
| guava | java | `cdb3863e02` | 0 / 11 | 100.0% |
| Newtonsoft.Json | csharp | `52fa3aef1f` | 2 / 6 | 66.7% |
| serilog | csharp | `43105b3509` | 3 / 7 | 57.1% |
| okhttp | kotlin | `b7d98b0c8e` | 98 / 281 | 65.1% |
| laravel-framework | php | `1f4b7cde51` | 2 / 11 | 81.8% |
| rubocop | ruby | `66964fd16b` | 0 / 14 | 100.0% |
| ripgrep | rust | `3e85c6c148` | 9 / 63 | 85.7% |
| Alamofire | swift | `d0c82bba28` | 2 / 24 | 91.7% |
| nvm | shell | `eb0c8b95c8` | 0 / 61 | 100.0% |
| redis | c | `15d19442c4` | 56 / 213 | 73.7% |
| all | | | 4,021 / 16,133 | 75.1% |

Most public contracts (96.1%) and most doc sections (75.1%) have no exact-name link, in every
language measured. That sizes the need for prose linking.

## Recommendation

For now: keep exact-name linking as is, and decide between improving it and waiting for prose
linking after the scenario 7 cold runs. The no-exact-link shares show that prose linking would
reach most contracts and sections, but prose linking waits on the classifier passing card 1484,
and the outcome rule scores agent tokens, success and wall time, which are not measured yet.
