# `rco baseline --tasks` on rco's own history, at `c082ebd1d7a1`

Card 1418. The output of `rco baseline --tasks --format markdown` run in a clone of release/0.2.1 at **`c082ebd1d7a176867f57d3aeaa84305121a4002d`** (rco 0.2.0), tokenizer tiktoken o200k_base, the same for both sides. The JSON form is `rco.baseline.tasks/1`.

**Modeled, not a live agent run.** rco is charged only for the JSON fields the task reads; grep and git are charged their full stdout, plus re-scans and follow-up file slices. Which fields a task reads is a judgement fixed in `src/rco/measure/tasks.py`. No edit, test run or retry loop of a real agent is counted.

## Inputs

- T1, T2 and T4 use commits of this repo's history: T1 and T2 `11acbd278740` (the newest code commit that also changes a test file, parent `2a8f96ac6bd5`); T4 `2ea3230d7f02` (the newest of the last 12 code commits that changes a public definition).
- T3 and T5 use the two newest diverged branch tips of merge commits: `8c9faeb41a2a` and `ec990583709f`, onto their merge-base `1e529d6f6c2d` for T5.
- A task whose input the history lacks is printed as skipped with the reason, not as a pass.

## Truth answers

Truth never comes from rco. T1: the definition's file and line from `ctags -x` on the file at the commit (the rco row is correct when its path matches and the line falls in its line range). T2: the test files the commit itself changed must be selected. T3 and T5: `git merge-tree --write-tree` (so the git side of those two is its own truth). T4: `ctags -x` public definitions (no leading underscore, no nested function) added, removed or with a changed first line in non-test code files; a side is correct when it covers all of them.

## Results

| task | side | steps | re-scans | printed | used | follow-up | task cost | density | correct |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| T1 find a definition and open it to change its signature | rco | 2 | 0 | 676 | 27 | 303 | **330** | 0.08 | yes |
| T1 find a definition and open it to change its signature | grep | 2 | 0 | 129 | 15 | 303 | **432** | 0.03 | yes |
| T2 which tests to run for the commit | rco | 1 | 0 | 7675 | 408 | 0 | **408** | 1.0 | yes |
| T2 which tests to run for the commit | grep | 2 | 0 | 3325 | 533 | 0 | **3325** | 0.16 | yes |
| T3 can a branch merge onto another | rco | 1 | 0 | 300 | 9 | 0 | **9** | 1.0 | yes |
| T3 can a branch merge onto another | git | 1 | 0 | 23 | 4 | 0 | **23** | 0.17 | yes |
| T4 contract changes of the commit | rco | 1 | 0 | 2808 | 392 | 0 | **392** | 1.0 | yes |
| T4 contract changes of the commit | grep (definition-line scan) | 1 | 0 | 314 | 314 | 0 | **314** | 1.0 | yes |
| T5 merge order of two open branches | rco | 1 | 0 | 12128 | 66 | 0 | **66** | 1.0 | yes |
| T5 merge order of two open branches | git | 3 | 0 | 83 | 83 | 0 | **83** | 1.0 | yes |

Read it as a measurement on one commit and one branch pair, not as a rate. On this run rco cost less than grep or git on T1, T2, T3 and T5, and more on T4 (a definition-line scan of the diff is cheaper there). In T2 and T5 rco prints far more than the task reads (T2: 7,675 printed, 408 used; T5: 12,128 printed, 66 used); the cost shown assumes an agent that reads only the fields it needs.

## Limits

- Field selection is assumed, not observed in a real agent.
- Grep's definition choice (first non-test hit that looks like a definition) and its follow-up read (to the next line indented no deeper) are fixed heuristics.
- ctags truth covers named definitions only, not constants, fields or behavior.
- One commit and one pair per task; rerun on another sha for another sample.
- T3 and T5 need two diverged merge-commit branch tips in the last 40 merges.
- `rco baseline` with no flags and `--grep` are unchanged: they remain a per-commit outline estimate, not task cost.
