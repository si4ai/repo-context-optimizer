# Map-era baseline: rco vs grep on real commits (cards 1405, 1341)

Measured 2026-12-03 (America/Los_Angeles) with `rco baseline --since 2026-11-01` and `rco baseline --since 2026-11-01 --grep` (rco 0.2.0 code at the release/0.2.1 tip, tiktoken `o200k_base`, exact, universal-ctags 6.1.0). Each run reads real commits from the repo's own history. Nothing is replayed and no agent runs. The unit is the code files a commit changed, nothing else (no import neighbors, no callers), so this is the outline estimate, not task cost; task cost is `rco baseline --tasks` (card 1418).

| repo | head | commits (rco / grep; skipped) | rco median tokens | grep median tokens | rco total | grep total | saved vs grep | commits where rco is larger |
|---|---|---|---|---|---|---|---|---|
| repo-context-optimizer | `c314c20` (release/0.2.1) | 266 / 266; 5 | 2,540.5 | 6,505 | 1,269,855 | 3,494,447 | 63.7% | 23 of 266 |
| the-mill | `f6daf98` (main) | 298 / 302; 3 | 3,893 | 21,558 | 2,916,720 | 24,739,323 | 88.2% | 6 of 298 (2 of them where grep printed 0 tokens) |
| md2xarticle | `2192951` (main) | 24 / 24; 0 | 4,461 | 9,740 | 134,783 | 308,319 | 56.3% | 1 of 24 |

Medians and totals use the commits both methods measured (the-mill: 298 of 302; grep counted four more). "Larger" means rco's tokens for that commit exceed grep's for the same commit.

How it was run: `rco baseline --since 2026-11-01 [--grep] --repo REPO --format json`, three repos at the same time on a shared 8-core box that other jobs were also using. The wall times are for the whole run, not a latency figure:

| repo | rco method | grep method |
|---|---|---|
| repo-context-optimizer (266 commits) | 55 s | 5 s |
| the-mill (298 commits) | 244 s | 12 s |
| md2xarticle (24 commits) | 2 s | 1 s |

The per-commit JSON, the three logs and the script are in the card's evidence folder (`/workspace/rco021/leftovers/1405/`).

## What the numbers say

- rco's outline is smaller than grep's output on 558 of 588 commits (95%), and 56% to 88% smaller in total. That is the outline estimate only.
- The commits where rco is larger are mostly one to four changed files whose outline holds more than the ctags-plus-grep lines for the same files (for example `d39b8de` on this repo: 2,037 vs 1,838). The largest gaps on the-mill are `95280cc` (24,133 vs 6,108, one file) and `0934ed7` (22,664 vs 6,203, two files).
- Card 1341's done-when asks for at most 2 losses per repo. Measured with the only comparison `rco baseline` makes (rco vs grep), that is not met on this repo (23) or the-mill (6); it is met on md2xarticle (1). Card 1341 defined a loss against reading the changed files with no tool, and `rco baseline` does not print that figure (see the gaps), so the card's own definition cannot be checked with the command as it is.

## Gaps: what `rco baseline` cannot measure

1. **The no-tool side.** There is no "without rco" column: the full text of the changed files is not counted, so a loss against plain reading (card 1341's definition) cannot be read from the output.
2. **An empty outline looks like a win.** `nvm.sh` (49,000 tokens) has no function nodes in the map (see the shell finding in [lang-measurement](lang-measurement.md)). Its commits cost rco 65 to 82 tokens against grep's 49,000, which reads as a 99% saving but gives an agent nothing to find a function with.
3. **Whether the task finished.** Correctness, steps and reads after the first answer are not measured here.
4. **Bug-fix versus feature commits.** The window is every non-merge code commit since the date; there is no commit-type filter.
5. **Import neighbors and callers.** Excluded by design, so the cost of the map's `forest`, `trees` and `calls` fields is not in these totals. One real call, `rco map --for agent_coord/server/records/tree.py` on the-mill at `f6daf98`, prints 9,717 tokens, of which `forest` is 5,540, `trees` 2,312 and the file's own `parts` 1,752 (o200k_base, counted on the JSON fields).
6. **Performance.** Cold and warm builds, query latency, builds at 1, 4 and 8 workers with byte-identical output, and concurrent writers to the shared cache are not measured by this command; the figures above are whole-run wall time under load.
