# Architecture

rco has eleven top-level commands: `map`, `tree`, `forest`, `diff`, `tests`, `merge-check`, `suspects`, `baseline`, `verify`, `fingerprint` and `init`. `cli.py` only parses the arguments and routes each command through one `ROUTES` table to a `Spec` in `commands/`: its name, help, arguments and run, side by side. Map and tree have a file each; the rest are in `commands/reports.py`. The 0.1.9 command cards (1398 to 1403) have landed. Some modules behind them keep their old file names (`ci/affected.py`, `ci/triage.py`, `ci/plan.py`, `ci/live.py`, `core/pack.py`, `core/update.py`); the table below names the module behind each command.

## Design properties

- **Deterministic.** The same commit gives the same output. Trees are canonical JSON, and golden tests compare the bytes of whole maps.
- **One design for every language.** Each language is a package under `lang/` on a shared scanner; a test fails if any other module branches on a language name.
- **Checked.** Tests and a wheel smoke test run in CI, the cache protocol is model-checked with SPIN, and a hygiene check looks for secrets and personal identifiers.
- **Measured, not asserted.** Savings come from real history with losses counted, and each number names its sha.

## The layers

```mermaid
flowchart TB
    CLI["cli.py<br/>parses and routes (ROUTES)"] --> CMD

    subgraph CMD["commands/: one Spec per command"]
        direction LR
        CSPEC["map, tree, reports"]
    end

    subgraph WORK["What the commands call"]
        direction LR
        MEASURE["measure/<br/>baseline, metrics, meter,<br/>events"]
        CIG["ci/<br/>affected (tests), triage and<br/>plan (merge-check), suspects, live (verify)"]
        INIT["init.py<br/>rco.toml, CI job, hooks,<br/>agent files"]
    end

    subgraph CORE["core/: the map layer"]
        direction LR
        PACK["pack (the map), forest, diff,<br/>refs, render, update (preload)"]
        BUILD["build, the hub<br/>modules, redact, memo, coord"]
        GRAPH["imports, edges<br/>the file graph"]
        PACK --> BUILD
        PACK --> GRAPH
    end

    subgraph SIDE["Beside core"]
        direction LR
        STORE["store/<br/>SQLite store and the<br/>per-file facts cache"]
        PROSE["prose/<br/>mined, then derived"]
    end

    subgraph LANG["Languages"]
        direction LR
        EXTRACT["extract.py<br/>lists every extractor"]
        REG["registry.py<br/>picks by repo type and language"]
        SPECS["lang/#lt;language#gt;/<br/>python, sql, js, go, rust, sh,<br/>java, kotlin, csharp, php,<br/>ruby, css"]
        ENGINE["lang/engine<br/>shared scanner"]
        EXTRACT --> SPECS
        REG --> SPECS --> ENGINE
    end

    subgraph BASE["Shared base in core/"]
        direction LR
        GITREAD["gitread<br/>reads git"]
        CANON["canon<br/>canonical JSON"]
        MODEL["model<br/>Map, Tree, Node"]
        OUTPUT["output<br/>exit codes, reports"]
    end

    CMD --> WORK --> CORE
    CMD --> CORE
    CORE --> SIDE
    CORE --> LANG --> BASE

    classDef hub fill:#fff3b0,stroke:#b58900,stroke-width:2px
    class BUILD hub
```

Each arrow reads "uses". Not every edge is drawn: the table below has the real ones.

Read it top down. A command's `Spec` calls into `measure/`, `ci/`, `init.py` or straight into `core/`. In `core/`, `build` is the hub almost everything passes through; `pack`, `forest`, `diff` and `refs` (symbol references) sit on top of it, and `imports` builds the file graph from `edges`. `build` reads and writes per-file facts in the `store/` cache, and `pack` attaches prose from `prose/`. Every language, Python and SQL included, is a package under `lang/<language>/`: `extract.py` lists their extractors, and `registry.py` hands each file its language's rules (import edges, test files, build files, calls and references), which run on the shared `lang/engine` scanner. No module outside `lang/`, `registry.py` and `extract.py` names a language id or suffix; a test fails if one does.

The shared base is four small modules in `core/` every layer may use:

- `gitread` reads git.
- `canon` writes canonical JSON, so the same input gives the same bytes.
- `model` holds the Map, Tree and Node types.
- `output` handles exit codes and reports.

## Commands and the modules they call

| Command | What it does | Main modules it calls |
|---|---|---|
| `map` | Builds the module map for an agent, as JSON, filling the cache as it reads; `--list`, `--search` and `--get` look nodes up | `pack` (which uses `build`, `forest`, `imports`, `modules`, `contract`, `render`, `store`, `derive`, `registry`), `maplookup` |
| `map` `--preload`, `--clear` | fills the cache ahead of time and moves a pointer, or empties the cache | `update` (which uses `build`, `extract`, `modules`, `store`), then `prose` drains its queue |
| `tree` | Prints the Map (Trees) of a commit | `build` (which uses `extract`, `modules`, `redact`, `memo`), `render` |
| `forest` | Prints the computed Forest | `forest` (which uses `build`, `imports`, `edges`, `forest_model`, `registry`) |
| `diff` | Shows contract changes between two commits | `diff` (which uses `build`, `refs`, `edges`, `registry`) |
| `tests` | Lists the tests that can see a change | `affected` (which uses `diff`, `imports`, `modules`, `registry` for each language's build files) |
| `merge-check` | Text conflicts and affected branches per branch; `--order` gives a merge order | `triage` (which uses `build`, `diff`, `refs`); with `--order`, `plan` (which uses `affected`, `build`, `diff`, `imports`, `refs`, `forest`); with `--planned`, `overlap` (which uses `affected`, `diff`, `forest`, `modules`) |
| `suspects` | Lines worth a second look in a commit or a change (11 signs); candidates, not a verdict | `suspects` (which uses `suspect_rules`, `gitread`); with `--diff`, `suspect_diff` (which uses `suspects`, `diff`, `gitread`) |
| `fingerprint` | One hash per key of a function's output over a fixed corpus, for `[[tests.fingerprint]]` | `fingerprint` and `fingerprint_run` (the helper it runs in a separate process; uses nothing of rco) |
| `baseline` | Per-commit token estimate of changed parts, or of grep plus ctags with `--grep` | `baseline` (which uses `pack`, `diff`, `affected`, `metrics`, `memo`) |
| `verify` | Checks the map against captured real outputs | `live` (which uses `check` and the `sql` extractor), `build` |
| `init` | Sets up `rco.toml`, the CI job, hooks and agent files | `init`, `config`, `forest_model` (token estimate) |

`tests/test_architecture.py` fails if a command is missing from this table, or if a module named in the last column no longer exists under `src/rco`, so the page cannot quietly go stale. `tests/test_layout_mirror.py` checks that every module under `src/rco` has its test file in the mirrored folder under `tests/`.

## Repo types and languages in the registry

The registry is keyed by repo type and language. Every repo has the one type `any` today, and each language has one entry: the algorithms rco has always run. A second algorithm for a repo type or a language is a new entry, not a new branch in a command.
