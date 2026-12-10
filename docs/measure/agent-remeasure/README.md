# Agent remeasure kit (card 1497)

Cold agents with normal tools against the same agents with rco, on the 14 pinned repositories,
scored on tokens, success against a frozen key, and wall time. This directory is the phase 1
kit: everything that must be committed before the first run.

| file | what it is |
|---|---|
| [`tasks.md`](tasks.md) | the pinned repositories, the 16 tasks of scenarios 1 to 4, 6 and 7 with their prompts and answer shapes, and the stubs for scenarios 8 and 9 |
| [`arm-setup.md`](arm-setup.md) | how a run is launched through tw, what each arm gets, the record per run, scoring and the results table |
| [`setup/`](setup/) | `apply.sh` and the patch files that create the task branches |
| [`keys/`](keys/) | one answer key per task, with the method that computed it and its check |
| [`keys/SHA256SUMS`](keys/SHA256SUMS) | `sha256sum` of every key file; `cd keys && sha256sum -c SHA256SUMS` must pass before each run and at scoring |

Status: kit only. No cold run has been made. Results go to `results/` in a later change.

## How the keys were computed

From the pinned repositories with ground-truth methods, not from rco output:

- scenarios 1 and 2: rg over the tree, reading the code, the Python `ast` module for enclosing
  functions (django), directory listings for layouts;
- scenario 3: `git diff --name-status` and `git diff` over the range, `git show` of removed
  files at the base for visibility, rg at the newer commit for remaining uses;
- scenario 4: the full test suite at the pinned sha and at each task commit (Go:
  `go test -json`; django: `tests/runtests.py`), a key failure being a test that fails at the
  task commit and passes at the pinned sha; failing sets re-run once to check they are stable;
- scenario 6: `git merge-tree --write-tree` for every pair of branches and every one of the 24
  merge orders onto the pinned sha;
- scenario 7: rg for the flag or option name over every file, each hit read and sorted into
  user-facing text, code, the definition itself and history.

Where a key needs judgment, its file carries a `rubric` and the `check` says which lines are
required.

## Note for readers of this repository

The keys are public once committed. The runs keep them out of reach: the agent has no network
and its workspace holds only the target clone (see [`arm-setup.md`](arm-setup.md)).

## Run count and budget

16 tasks x 2 arms x 3 runs = 96 cold runs. Estimates, not measurements:

| part | runs | wall per run | tokens per run |
|---|---|---|---|
| S1, S2, S3, S6, S7 (no test suite) | 84 | 3 to 8 min | 40 k to 250 k |
| S4-cli (Go suite, about 2 min warm) | 6 | 5 to 15 min | 60 k to 300 k |
| S4-dj (django suite, about 3 min with 4 processes, up to 7 min under load) | 6 | 8 to 25 min | 60 k to 300 k |

Total: about 11 to 18 M tokens and about 11 agent-hours; at 3 runs at once, with S4 alone,
about 5 to 7 hours of wall time. The caps in [`arm-setup.md`](arm-setup.md) (40 minutes, 1.5 M
tokens per run) bound the worst case at 96 x 1.5 M.
