# Output contract

Output goes to stdout by default, or to `--out FILE`. `--format json` or `--format markdown` (or `md`), which renders the same object, or the shorthands `--json` and `--md`. The default follows who reads the output: `rco tree` (whole and `--for`), `rco forest`, `rco diff`, `rco merge-check`, `rco suspects`, `rco init`, `rco touch`, `rco map --for FILE...`, `rco map --doc-sync` and `rco tests` (a compact paged summary, card 1682), which an agent reads whole, print compact Markdown by default (`--format json` or `--json` for JSON); outputs meant for slicing by field or for scripts (`rco verify`, `rco baseline`, `rco fingerprint`, the whole-repo `rco map`, and `rco map --list/--search/--get/--clear/--doc-refs`) stay JSON by default. For one field, parse the JSON: `rco tests BASE HEAD --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["select"])'`. For a cold pass of every relevant piece, use Markdown: it is smaller (no repeated keys, quotes or escaping), e.g. `rco map --for FILE...`, which prints Markdown by default; `--format json` or `--json` asks for its JSON. Where `rco map --help` lists `--doc-text`, links default to `path:start-end` pointers relative to the git work-tree root; `--format json` gives structured pointers, and `--doc-text` prints the linked spans as raw Markdown. `rco tests --list` prints one pytest node ID (or whole test file) per line whatever `--format` says. Exit codes do not depend on the format.

Exit codes, so agents can script the commands:

| Code | Meaning |
|---|---|
| 0 | Ok (clean pack, no contract findings, triage all clean). |
| 1 | Findings, not an error: the report is complete (contract changed, Forest stale, a text conflict in `rco merge-check`, or a pair finding with `--order`). `rco diff` and `rco merge-check` say so on stderr and in `--help`. |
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

Each line is one append-only write of at most 4096 bytes: `O_APPEND` on POSIX,
and on Windows a handle opened with `FILE_APPEND_DATA` only, so the system
appends in one step. Concurrent runs on a local disk never tear, overwrite or
mix lines, and no lock is taken. A network filesystem is not guaranteed, so
lines may interleave there. Fallback: if the append-only write ever fails (a
torn, lost or overwritten line, for example `test_parallel_runs_no_torn_lines`
going red), take a byte-range lock around each write (`LockFileEx` on Windows,
`fcntl` or `flock` on POSIX). That costs one extra call per run and ends the
"no lock" claim. A failure to write the log, including a short write, is one note on
stderr and never changes the exit code. A usage error still writes a line
(`cmd` null, exit 2). Read it with `cat .rco/events.jsonl` or, for example,
`jq -c 'select(.cmd == "map")' .rco/events.jsonl`.
