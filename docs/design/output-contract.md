# Output contract

Output goes to stdout by default, or to `--out FILE`. `--format json` (the default for every command, card 1394) or `--format markdown`, which renders the same object. `rco tests --list` prints one pytest node ID (or whole test file) per line whatever `--format` says. Exit codes do not depend on the format.

Exit codes, so agents can script the commands:

| Code | Meaning |
|---|---|
| 0 | Ok (clean pack, no contract findings, triage all clean). |
| 1 | Findings (contract changed, Forest stale, or triage emitted a structural brief). `rco merge-check` never exits 1. |
| 2 | Usage error. |
| 3 | Internal error. |

## Events log

Once `.rco/` exists in the checkout (the first `rco map --preload` creates it), every
rco run appends one JSON line to `.rco/events.jsonl`. Without `.rco/`, nothing
is written in the tree, so read-only commands in a fresh clone still leave it
untouched. A `rco map` run still prints `map_tokens` and `map_skipped` as
one note on stderr. `--help` and
`--version` are not runs and write no line.

| Key | Type | What it holds |
|---|---|---|
| `v` | int | line format version, `1` |
| `run` | string | random id of this run (32 hex) |
| `ts` | string | UTC start time, `YYYY-MM-DDTHH:MM:SSZ` |
| `cmd` | string or null | the command: `update`, `map`, `metrics measure`, ...; null when the arguments did not parse (exit 2) |
| `exit` | int | the exit code the command returned |
| `store` | string or null | the store's `main` pointer when the run ended |
| `head` | string or null | `git rev-parse HEAD` when the run ended |
| `ms` | int | duration in milliseconds |
| `for` | list or null | `rco map` only: the `--for` paths as repo paths (cut to fit the line) |
| `for_cut` | int | only when the `--for` list was cut: how many paths were dropped |
| `map_tokens` | int | `rco map` only: estimated tokens of the map JSON (its `used`) |
| `map_skipped` | bool | `rco map` only: true when the map was a nothing-to-add skip |
| `planned` | int | `rco merge-check --planned` only: files in the planned list, once resolved |
| `compared` | int | `--planned` only: other cards and open branches compared |
| `flags` | int | `--planned` only: how many of those overlap the planned list |
| `flagged` | list | `--planned` only: `card:NAME` or `branch:NAME` of the first 8 that overlap |

Each line is one `O_APPEND` write of at most 4096 bytes (on Windows, a write to
a handle opened for append only), so concurrent runs on a local disk never tear,
overwrite or mix lines; no lock is taken. On a network
filesystem `O_APPEND` is not guaranteed atomic, so lines may interleave
there. A failure to write the log, including a short write, is one note on
stderr and never changes the exit code. A usage error still writes a line
(`cmd` null, exit 2). Read it with `cat .rco/events.jsonl` or, for example,
`jq -c 'select(.cmd == "map")' .rco/events.jsonl`.
