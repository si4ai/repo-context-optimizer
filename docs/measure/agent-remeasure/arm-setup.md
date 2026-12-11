# Agent remeasure: arm setup

How each cold run of card 1497 is launched, what each arm gets, and how a run is recorded and
scored. Tasks: [`tasks.md`](tasks.md). Keys: [`keys/`](keys/), frozen by
[`keys/SHA256SUMS`](keys/SHA256SUMS).

## The outcome rule

The reward for an rco command is tokens saved on the agent's work, with task success no lower
and wall time no worse than the normal tools a cold agent would use (grep, reading files, git,
the full test suite, a plain model review). Link precision, classifier F1 and suspects recall are
guards, not goals.

## Versions frozen with this kit

Kit version 3. Version 2 changed the version rows and the rco skill block (PR 325). Version 1 is the table as committed in PR 320, which pinned tw and mill 0.8.20 and rco 0.2.3. Version 3 (card 1534) changes `keys/S4-cli.json`, which now also accepts the two publish tests that run only when the panicking `TestPublishRun/duplicate_tag_errors` subtest is skipped, and rewords the prompt frame in `tasks.md` so the answer block is the answer object itself. The rco row below now names release/0.2.4 at `07460e08` (PR 326) or later; the other rows are unchanged from version 2.

| part | value |
|---|---|
| tw and mill pack | `0.8.21` (`tw --version`); each run log repeats it |
| rco, rco arm only | `repo-context-optimizer` 0.2.4, built from release/0.2.4 at `07460e08` or later (not on the package index before the fold), in its own virtualenv; the commit it was built from and its sha256 go in each run record |
| rco skill, rco arm only | `docs/guide/examples/AGENTS.rco.md` on release/0.2.4 (card 1521), sha256 `f7cc42046dad634372ddd78a4fc373ca9729bdc3eebe7066eaead925a0a9d9a3` |
| repositories | the 14 pinned shas in [`tasks.md`](tasks.md) |
| agent | one harness, one model id and one settings set for all 96 runs, named in every result row |

A change to any row after the first run is a new kit version: the runs so far do not count
toward it.

## One run

1. Workspace: a fresh clone of the task's repository at its pinned sha in a new empty
   directory. For a task with branches, run `setup/apply.sh TASK DIR` and check the tips
   against [`tasks.md`](tasks.md). No `.rco/` directory, no `RCO_FACTS_DB`, no store left from an
   earlier run (cold). A new HOME per run.
2. Isolation: no network for the agent. The workspace holds only the target clone: no rco
   checkout, no copy of this kit and no other run's output.
3. Start the run through tw, as a direct child of the shell that holds the desk's sitting connect,
   in one shell:

   ```sh
   bash -c 'mill connect DESK >/dev/null 2>&1 & trap "kill $!" EXIT; tw --card 1497 AGENT_CMD PROMPT_FILE > RUN_LOG 2>&1'
   ```

   `AGENT_CMD` is the headless agent with the arm's PATH and skill. tw's first stderr line (the
   watch id, the pid and the log path) and `tw --version` go into the run record. A run that did
   not go through tw does not count and is not rerun under the same id.
4. Prompt: the frame of [`tasks.md`](tasks.md), then the task prompt, nothing else. The agent
   gets no hint from an earlier run.
5. Stop: when the agent ends its reply, or at the cap of 40 minutes or 1.5 M total tokens,
   whichever comes first. A capped run is scored as a failure with its tokens and time.

## Test environment, both arms

The same for both arms, set before the prompt and logged:

| repo | what the run machine provides |
|---|---|
| cli | Go 1.27.3 with the module cache filled for the pinned sha; `GOFLAGS=-timeout=3m`, because `internal/prompter` waits on a terminal and hangs at the pinned sha with no terminal |
| django | Python 3.13 virtualenv with the clone installed editable and `tblib` (parallel `runtests.py` needs it to report errors); SQLite settings, no other database |
| the rest | no test runner is needed by their tasks |

Known failures at the pinned shas on that environment are listed in each key as
`baseline_env_failures` and are ignored by the checks.

## What each arm gets

| | normal-tools arm | rco arm |
|---|---|---|
| shell, git, grep and rg, reading files | yes | yes |
| the repository's own test runner and full suite | yes | yes |
| `rco` on PATH | no (`command -v rco` must fail; checked and logged before the prompt) | yes, 0.2.4 above |
| rco skill | no | the 0.2.4 `AGENTS.rco.md` block, given through the harness's instruction or skill slot, not written into the checkout |
| prompt frame last line | none | "rco is installed and its skill is available." |

Everything else (model, harness, settings, caps, machine) is the same.

## Order and load

Runs go in pairs: one normal-tools run and one rco run of the same task, back to back, with the
arm that goes first alternating per pair. Record the 1-minute load average at the start and the
end of each run. At most 3 runs at once, and a task that runs a test suite (S4) runs alone.
Three pairs per task make the 3 runs per cell.

## Recording

One JSON object per run, appended to `results/runs.jsonl` (schema `rco.agent_remeasure.run/1`):

| field | meaning |
|---|---|
| `run_id` | `TASK-ARM-N`, N from 1 |
| `task`, `scenario`, `repo`, `language` | from [`tasks.md`](tasks.md) |
| `arm` | `normal` or `rco` |
| `kit_sha` | the commit of this kit |
| `tw_pack` | `tw --version` printed in the run |
| `tw_watch` | the watch id from tw's start line |
| `rco_version` | `rco --version` in the rco arm, `null` in the normal arm |
| `agent` | harness, model id, settings digest |
| `tokens_in`, `tokens_cached_in`, `tokens_out`, `tokens_total` | from the platform's usage report for the whole run; the log carries `TOKENS source=platform` |
| `wall_s` | seconds from tw's start line to the agent process exit |
| `tool_calls`, `rco_calls` | counted from the run log |
| `load_start`, `load_end` | 1-minute load average |
| `answer` | the parsed ANSWER block, or `null` |
| `success` | the key's check applied to `answer`; `false` when `answer` is `null` or the run hit a cap |
| `checks` | per-check booleans and the guard values the key names |
| `capped` | `null`, `time` or `tokens` |

Tokens without a platform count do not count: such a run is marked `tokens_source: proxy`,
kept in the log, and left out of every token figure (the rule `tools/phase3_ab.py` already
applies). Characters divided by 4 are never reported as tokens.

## Scoring

- Success comes from the key file only: its `check` text, applied to the ANSWER block. Where the
  key has a `rubric`, the scorer marks each required rubric line met or not and the run succeeds
  only when all required lines are met. The scorer does not see which arm a run came from.
- The keys are frozen before the first run. A key that turns out wrong is fixed only in a new kit
  version with new runs; the table then reports both, never an edited old key.
- Every cell reports 3 or more runs. A single run is never reported on its own.

## Results table

One table per scenario in `results/README.md`, one row per task and arm:

| task | repo | arm | runs | success | tokens_total median (min-max) | wall_s median (min-max) |
|---|---|---|---|---|---|---|

Then, per rco command, a verdict line under the outcome rule. `verify` and `baseline` get no verdict: scenario 5 is removed (see [`tasks.md`](tasks.md)).

- **better**: rco success is no lower, rco wall time median is no worse (within 10 percent or
  20 s, the noise bound of the earlier measures), and rco tokens are lower on most tasks;
- **equal**: success and wall time within those bounds and tokens within 10 percent;
- **worse**: anything else. A worse command goes on a card for its owner.

Success is compared as successes out of runs per arm. Token and wall-time medians use the
successful runs of each arm, with that count printed beside each figure; a task where either arm
has no successful run reports success only.
