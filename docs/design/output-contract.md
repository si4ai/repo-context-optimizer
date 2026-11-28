# Output contract

Output goes to stdout by default, or to `--out FILE`. `--format markdown` (default) or `--format json`.

Exit codes, so agents can script the commands:

| Code | Meaning |
|---|---|
| 0 | Ok (clean pack, no contract findings, triage all clean). |
| 1 | Findings (contract changed, Forest stale, or triage emitted a structural brief). `rco notice` never exits 1. |
| 2 | Usage error. |
| 3 | Internal error. |

## Events log

Once `.rco/` exists in the checkout (the first `rco update` creates it), every
rco run appends one JSON line to `.rco/events.jsonl`. Without `.rco/`, nothing
is written in the tree, so read-only commands in a fresh clone still leave it
untouched. A `rco pack` run still prints `pack_tokens`, `pack_budget`,
`pack_skipped` and `pack_overrun` as one note on stderr. `--help` and
`--version` are not runs and write no line.

| Key | Type | What it holds |
|---|---|---|
| `v` | int | line format version, `1` |
| `run` | string | random id of this run (32 hex) |
| `ts` | string | UTC start time, `YYYY-MM-DDTHH:MM:SSZ` |
| `cmd` | string or null | the command: `update`, `pack`, `metrics measure`, ...; null when the arguments did not parse (exit 2) |
| `exit` | int | the exit code the command returned |
| `store` | string or null | the store's `main` pointer when the run ended |
| `head` | string or null | `git rev-parse HEAD` when the run ended |
| `ms` | int | duration in milliseconds |
| `for` | list or null | `rco pack` only: the `--for` paths as repo paths (cut to fit the line) |
| `for_cut` | int | only when the `--for` list was cut: how many paths were dropped |
| `pack_tokens` | int | `rco pack` only: estimated tokens of the pack |
| `pack_budget` | int | `rco pack` only: the budget used for that run |
| `pack_skipped` | bool | `rco pack` only: true when the pack was a nothing-to-add skip |
| `pack_overrun` | int | `rco pack` only: tokens over budget, or 0 |

Each line is one `O_APPEND` write of at most 4096 bytes, so concurrent runs on
a local disk never tear or mix lines; no lock is taken. On a network
filesystem `O_APPEND` is not guaranteed atomic, so lines may interleave
there. A failure to write the log, including a short write, is one note on
stderr and never changes the exit code. A usage error still writes a line
(`cmd` null, exit 2). Read it with `cat .rco/events.jsonl` or, for example,
`jq -c 'select(.cmd == "pack")' .rco/events.jsonl`.
