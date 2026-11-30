# Architecture

rco has 16 top-level commands. One of them, `metrics`, has four subcommands: `summary`, `measure`, `check` and `bypass`. `cli.py` only parses the arguments and routes each command through one `ROUTES` table to a `Spec` in `commands/`: its name, help, arguments and run, side by side. Pack, check, tree, update and `metrics measure` have a file each; the rest are in `commands/reports.py`.

## The layers

```mermaid
flowchart TB
    CLI["cli.py<br/>parses and routes (ROUTES)"] --> CMD

    subgraph CMD["commands/: one Spec per command"]
        direction LR
        CSPEC["map, check, tree, update,<br/>metrics_measure, reports"]
    end

    subgraph WORK["What the commands call"]
        direction LR
        MEASURE["measure/<br/>replay, metrics, meter,<br/>bypass, events"]
        CIG["ci/<br/>affected, check, triage,<br/>pin, plan, live"]
        INIT["init.py<br/>rco.toml, CI job, hooks,<br/>agent files"]
    end

    subgraph CORE["core/: the map layer"]
        direction LR
        PACK["pack, forest, diff,<br/>refs, render, update"]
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
| `tree` | Prints the Map (Trees) of a commit | `build` (which uses `extract`, `modules`, `redact`, `memo`), `render` |
| `check` | Checks a map or forest against the code | `check` in `ci/` (which uses `build`, `forest`, `fixture`, `prose` flags) |
| `diff` | Shows contract changes between two commits | `diff` (which uses `build`, `refs`, `edges`, `registry`) |
| `affected` | Lists the tests that can see a change | `affected` (which uses `diff`, `imports`, `modules`, `registry` for each language's build files) |
| `init` | Sets up `rco.toml`, the CI job, hooks and agent files | `init`, `config`, `forest_model` (token estimate) |
| `live` | Checks the map against captured real outputs | `live` (which uses `check` and the `sql` extractor), `build` |
| `update` | Publishes a commit to the store | `update` (which uses `build`, `extract`, `modules`, `store`), then `prose` drains its queue |
| `map` | Builds the module map for an agent, as JSON | `pack` (which uses `build`, `forest`, `imports`, `modules`, `contract`, `render`, `store`, `derive`, `registry`) |
| `replay` | Estimates rco's saving on recent commits | `replay` (which uses `pack`, `affected`, `diff`, `imports`, `edges`, `metrics`, `memo`) |
| `triage` | Gives a clean or structural hint per branch | `triage` (which uses `build`, `diff`, `refs`) |
| `notice` | Lists other branches using this PR's changes | `triage` (same dependencies) |
| `plan` | Builds a merge plan across branches | `plan` (which uses `affected`, `build`, `diff`, `imports`, `refs`, `forest`) |
| `forest` | Prints the computed Forest | `forest` (which uses `build`, `imports`, `edges`, `forest_model`, `registry`) |
| `pin` | Pins files' contract | `pin` (which uses `build`, `diff`, `modules`, `render`) |
| `drift` | Reports drift from the pins | `pin` |
| `metrics` `summary`, `measure`, `check` | Token-efficiency metrics per PR | `metrics` (which uses `meter`, `imports`, `diff`, `registry`) |
| `metrics` `bypass` | Lists code commits with no map run before them | `bypass` (which uses `affected`, `update`; it reads the events file that `events` writes) |

`tests/test_architecture.py` fails if a command is missing from this table, or if a module named in the last column no longer exists under `src/rco`, so the page cannot quietly go stale. `tests/test_layout_mirror.py` checks that every module under `src/rco` has its test file in the mirrored folder under `tests/`.

## Repo types and languages in the registry

The registry is keyed by repo type and language. Every repo has the one type `any` today, and each language has one entry: the algorithms rco has always run. A second algorithm for a repo type or a language is a new entry, not a new branch in a command.
