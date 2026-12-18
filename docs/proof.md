## Measured with agents: the 0.2.4 remeasure

Cold coding agents ran 16 tasks in two arms, without rco (normal) and with rco, three times each (96 runs, card 1497, release/0.2.4 at `796b51e`, kit version 3). All 96 answers parsed. The measure ran before the `merge-check --order` speed fix (redis about 9 s to about 3 s, transformers 46 s to about 21 s, byte-identical output), so it does not include that speed-up.

- Success was near the ceiling in both arms: 45/48 normal and 47/48 with rco (the earlier pass at `5b38f0c`: 48/48 and 47/48). 18 runs need a human check of a rubric answer; all 18 succeeded.
- Only one cell differs: S4-cli (a one-line change to `ghrepo` in cli). Normal went from 3/3 to 0/3 and rco stayed at 2/3. All three normal runs and one rco run picked the direct callers of `ghrepo` and missed `Test_BaseRepo`, `Test_OverrideBaseRepo` and `Test_SmartBaseRepo` in `pkg/cmd/factory`. Same task, same key: the normal swing is variance on one hard indirect-caller key, not an rco effect.
- So the remeasure shows no outcome gain, and any value claim for rco has to rest on cost, tokens and time, not on success. This run did not record them (its results hold success and checks only), so this README makes no cost claim from it; the token comparison is the modeled replay in [The proof](#the-proof-tokens-to-finish-a-task).
- Uptake, from the 48 rco answers: `rco diff` named in 12, `rco merge-check` in 9, `rco tests` in 7, `rco map --preload` in 3, `--stale-docs` in 3, `rco map --for` in 1, `rco tree` and `--doc-refs` in none.

What the measure found, and where each stands:

- Fixed after it, in 0.2.4: `rco diff --stale-docs` now links a name inside a fenced code example (vite `server-options.md:302`, card 1553); `rco diff` names the package-private types of a removed Java file (card 1563); `rco merge-check --order` prints a summary first and cuts each long list to 10 entries, with `--detail` for all of them (387,167 bytes to 5,852 on a four-branch Terraform plan, card 1565); `merge-check --order` reads each blob once per run and is about 3 times faster on redis and 2.2 times on transformers.
- Not a bug: `rco tests --list` on Go selects 367 to 380 of 471 test files for the one-line `ghrepo` change. Checked against `go list -test -deps`, 237 packages have an affected test and rco selects all 237 plus one extra. 0.1.9 selected 125 of the 237 and missed 112; the selection since 0.2.1 is correct recall, not over-selection.
- Still open: the gaps listed under [Work in progress](../README.md#work-in-progress) in the README.

## The proof: tokens to finish a task

An agent that has to change a file usually greps for names, then reads whole files to see the signatures around them; most of those tokens go to finding its way, not editing. So rco is measured by the tokens an agent spends to complete a task with rco and without it (grep, ctags and reading files), counting rereads and repeated searches, and whether the answer is right.

Five tasks on rco's own history at release/0.2.1 `c082ebd1d7a1`, tiktoken `o200k_base`, printed by `rco baseline --tasks`. This is a **modeled agent, not a live agent run**: rco is charged only for the JSON fields the task reads plus any follow-up file slices; grep or git for its full stdout plus re-scans and follow-up slices. Which fields a task reads is a judgement fixed in the code. Truth answers come from git or ctags, never from rco. The run, its inputs and limits: [docs/baseline/rel021-tasks-c082ebd.md](baseline/rel021-tasks-c082ebd.md). Run it on your repo with `rco baseline --tasks`.

| task | tokens rco | tokens grep / git | right? |
|---|---|---|---|
| T1 find a definition and open it | 330 | 432 | both; reading the definition (303) is most of each |
| T2 which tests to run for a commit | 408 | 3,325 | both include the test the commit changed; rco lists 57 test files, grep 75 |
| T3 can a branch merge onto another | 9 | 23 | both; the git side is the truth |
| T4 contract changes of a commit | 392 | 314 | both cover the 7 public definitions that changed |
| T5 merge order of two branches | 66 | 83 | both; the git side is three merge-tree calls |

On this one commit and branch pair rco cost less on T1, T2, T3 and T5 and more on T4. What rco prints is often much more than what the task reads (T5: 66 used of 12,128 printed): the map offers more, and the modeled agent reads the fields it needs. `rco baseline --grep` is not that measurement: it estimates, per commit, the outlined parts of the files that commit changed against `ctags -x` plus a grep of those files, with no callers, field-selective reads, follow-up reads or multi-step tasks. The earlier modeled run at 0.1.9 is kept in [docs/baseline/rel019-c58e371-task-cost.md](baseline/rel019-c58e371-task-cost.md).

Earlier estimates, from the replay definition at rco `8730f35` (changed files plus their one-hop imports, budget 12000, tiktoken `o200k_base`): what an agent would read per commit with and without rco, not a run of an agent on a task. They have not been remeasured with `rco baseline`. Source: [the `8730f35` comparison](baseline/main-8730f35-compare.md).

- **Saved 45% to 65% of tokens on our own repos** since 1 Nov 2026 (win/tie/loss): md2xarticle `e0eee6f` 45.2% (18 commits, 13/5/0), this repo 62.5% (149, 121/20/8), the-mill `f6daf98` 64.8% (298, 205/88/5). **rco lost on 13 commits**, all after the same-folder import change, where the map followed those imports and cost more than reading the files.
- **grep and ctags saved more on the same commits.** Where rco sent a map, % saved for rco / aider's map at rco's size / ctags / grep of changed names: this repo (129 commits) 63.7 / 63.7 / 67.8 / 71.0, the-mill (210) 71.1 / 71.2 / 71.5 / 73.5. ctags and grep there borrowed rco's import graph and changed-name list, so a compact outline, not rco alone, is what saves the tokens.
- **Not measured: a live agent's tokens to finish a task, and whether it does the task better.** The task table above is a model of an agent.

What each command prints next to the grep, git or ctags sequence it replaces, with right-or-wrong checks and timings, is an appendix: [output size per command, not task cost](baseline/rel019-c58e371-task-cost.md#appendix-output-size-not-task-cost). Grep often prints less per command; that is not what a task costs.

## How rco is built

```mermaid
flowchart TB
    A["11 commands<br/>commands/: one Spec each"] --> B["Map layer<br/>core/: build, forest, diff, refs"]
    B --> R["Reader layer<br/>core/reader.py: BaseReader, Sources"]
    R --> S["Cache<br/>store/: SQLite, filled on read"]
    R --> G["gitread<br/>reads git, on a cache miss"]
    B --> C["File graph<br/>imports, edges"]
    C --> D["Language registry"]
    D --> E["lang/&lt;language&gt;/ on a shared engine"]
    E --> F["Shared base<br/>gitread, canon, model, output"]
```

Deterministic, one design for every language, checked in CI and with SPIN, and measured with losses counted: [docs/architecture.md](architecture.md) has why, the layers and the module behind each command. Design, roadmap and process: [docs/design/](design/).
