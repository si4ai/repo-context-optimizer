# Architecture

rco has 16 top-level commands. One of them, `metrics`, has four subcommands: `summary`, `measure`, `check` and `bypass`. This page describes the code **as of restructure step 1 ([PR 119](https://github.com/si4ai/repo-context-optimizer/pull/119))**, with `cli.py` still routing each command. Steps 2 and 3 change the folders, not what the layers do (see [what changes next](#what-changes-next)).

## The layers

```mermaid
flowchart TB
    subgraph CMD["Commands: cli.py routes each one"]
        direction LR
        CORE["core commands<br/>tree, check, diff, init, live,<br/>update, pack, forest, pin, drift"]
        MEASURE["measure/<br/>replay, metrics, bypass"]
        CIG["ci/<br/>affected, triage, notice, plan"]
    end

    subgraph MAPL["Map layer"]
        direction LR
        REFS["refs<br/>symbol references"]
        FOREST["forest<br/>module layer"]
        BUILD["build, the hub<br/>extract, modules, redact, memo"]
        STORE["store<br/>SQLite"]
        PROSE["prose<br/>mined, then derived"]
        REFS --> BUILD
        FOREST --> BUILD
    end

    subgraph GRAPH["File graph"]
        direction LR
        IMPORTS["imports"] --> EDGES["edges"]
    end

    subgraph LANG["Languages"]
        direction LR
        REG["registry<br/>picks by repo type and language"] --> SPECS["lang/#lt;language#gt;/ specs<br/>go, js, rust, java, csharp,<br/>kotlin, php, sh"] --> ENGINE["lang/engine<br/>shared scanner"]
    end

    subgraph BASE["Shared base"]
        direction LR
        GITREAD["gitread<br/>reads git"]
        CANON["canon<br/>canonical JSON"]
        MODEL["model<br/>Map, Tree, Node"]
        OUTPUT["output<br/>exit codes, reports"]
    end

    CMD --> MAPL --> GRAPH --> LANG --> BASE

    classDef hub fill:#fff3b0,stroke:#b58900,stroke-width:2px
    class BUILD hub
```

*As of step 1, PR 119.* Each arrow reads "uses". Not every edge is drawn: the table below has the real ones. Python and SQL are read by their own extractors in `extract/`, not by a `lang/` package.

Read it top down. A command asks the map layer for what it needs. `build` is the hub almost everything passes through, and `refs` (symbol references) and `forest` (the module layer) sit on top of it. `imports` builds the file graph from `edges`, and both look up each language's rules in the registry. The registry hands each file its `lang/<language>/` spec, which runs on the shared `lang/engine` scanner. No module outside `lang/` and `registry.py` branches on a language name; a test fails if one does.

The shared base is four small modules every layer may use:

- `gitread` reads git.
- `canon` writes canonical JSON, so the same input gives the same bytes.
- `model` holds the Map, Tree and Node types.
- `output` handles exit codes and reports.

## Commands and the modules they call

| Command | What it does | Main modules it calls |
|---|---|---|
| `tree` | Prints the Map (Trees) of a commit | `build` (which uses `extract`, `modules`, `redact`, `memo`), `render` |
| `check` | Checks a map or forest against the code | `build`, `forest`, `prose` flags, `fixture` |
| `diff` | Shows contract changes between two commits | `build`, `refs`, `edges`, `registry` |
| `affected` | Lists the tests that can see a change | `diff`, `imports`, `modules`, `registry` (each language's build files) |
| `init` | Sets up `rco.toml`, the CI job and hooks | `config`, `forest_model` (token estimate) |
| `live` | Checks the map against captured real outputs | `check`, `sql` |
| `update` | Publishes a commit to the store | `build`, `extract`, `modules`, `store`. After it runs, `cli.py` drains the prose queue through `prose`. |
| `pack` | Builds the module map for an agent | `build`, `forest`, `imports`, `modules`, `render`, `store`, `derive` (prose), `registry` |
| `replay` | Estimates rco's saving on recent commits | `pack`, `affected`, `diff`, `imports`, `edges`, `metrics`, `memo` |
| `triage` | Gives a clean or structural hint per branch | `build`, `diff`, `refs` |
| `notice` | Lists other branches using this PR's changes | `triage` (same dependencies) |
| `plan` | Builds a merge plan across branches | `affected`, `build`, `diff`, `imports`, `refs`, `forest` |
| `forest` | Prints the computed Forest | `build`, `imports`, `modules`, `edges`, `forest_model`, `python`, `registry` |
| `pin` | Pins files' contract | `build`, `diff`, `modules`, `render` |
| `drift` | Reports drift from the pins | `pin` |
| `metrics` `summary`, `measure`, `check` | Token-efficiency metrics per PR | `metrics` (which uses `imports`, `diff`, `registry`) |
| `metrics` `bypass` | Lists code commits with no pack run before them | `bypass` (which uses `affected`, `update`; it reads the events file that `events` writes) |

The check against the code at the commit this page was written for found four differences from the first draft of this table:

- The count is 16 top-level commands, not 18. With `metrics` counted as its four subcommands it would be 19.
- `update` does not call `prose` itself. `cli.py` drains the prose queue after `update` returns.
- `bypass` does not import `events`. It reads the events file that `events` writes.
- `tree` has no module of its own. `cli.py` calls `build` and prints the result through `render`.

`tests/test_architecture.py` fails if a command is missing from this table, or if a module named in the last column no longer exists, so the page cannot quietly go stale.

## What changes next

Restructure is card 1372, in three steps. Step 1 (PR 119) moved each language into `lang/<language>/` on the shared engine and added the registry. Step 2 sorts the rest into `core/` (the shared base and the `build` pipeline), `measure/` (`replay`, `metrics`, `bypass`) and `ci/` (`affected`, `triage`, `notice`, `plan`). Step 3 gives each command a thin file in `commands/` behind its own interface. The diagram above already groups the commands the way step 2 will. This page must be updated in the same PR as each step.

The registry is keyed by repo type and language. Every repo has the one type `any` today, and each language has one entry: the algorithms rco has always run. A second algorithm for a repo type or a language is a new entry, not a new branch in a command.
