# Merge planning beyond `rco merge-check --order`

**Status:** `rco merge-check --order` ships the simple, deterministic part: changed symbols, signatures, calls, module dependencies, shared tests, and a merge order for branches that already exist. `rco merge-check --planned` (card 1229) ships the claim-time part: a card's planned file list against other cards' lists and open branches, as a hint. Everything else below is still a proposal, and its scope is still to be discussed.

**Where it lives:** in the mill, as a host report plus a desk CLI command. The optimizer later feeds it a file- and function-level map in place of the plain diffs.

**What it does:**

- For open PRs, or a card's planned file list, it reports which ones collide on the same files or lines.
- It groups the rest into lanes that can land in any order.
- It suggests a merge order and names which PR needs a rebase after each merge.
- It previews collisions before code is written.

**Design:** deterministic, with no LLM. Data gathering is kept separate from the conflict graph so the optimizer's map can plug in later. It is a visible check or hint, never a hard block.

**Quick win:** generate the CHANGELOG at release time, so PRs stop conflicting on it.

**Possible split:** Builder takes the server report and the graph; grok-tui takes the CLI. The two agree on the JSON shape first.

**Open questions for the scope discussion:** line-level or function-level granularity; whether it is advisory only or wired into Validator; the CHANGELOG format.

## Claim-time hint (card 1229)

`rco merge-check --planned FILE [--card NAME] [--others FILE] [BRANCH...]` reads the planned list of the card being claimed, other claimed cards' lists, and each open branch's changed files, and prints which of them overlap: the same file, the same source module, or a module that depends on the other's in the Forest of the target. The file formats are in [commands](../commands.md#rco-merge-check-branch---onto-target---base-base---head-head---order---planned-file---card-name---others-file). It is deterministic, never blocks a claim (exit 0), and never sets a merge order. Its output is a hint to read, not an input Validator uses.

**Who does what.** The rco side is this command. The claim hook is on the mill side: at `mill claim`, read the card's planned files, collect the other claimed cards' text into an `rco.plans/1` file, list the open branches, run the command in the card's repo, and show the output on the claim. The wording of the hint and of the claim step is Gardener's: every sentence the command prints is in `src/rco/ci/overlap.py` (`TITLE`, `LIMITS`, and the lines of `to_markdown`).

### Weekly measure (card 1229)

The card's measure is overlaps flagged at claim time against overlaps first found later, in PR CI (`rco merge-check` on the pull request) or as a merge conflict, per ISO week. Done only if claim-time flags catch overlaps that CI would otherwise find first.

- **Flagged at claim time.** Every `--planned` run writes `planned`, `compared`, `flags` and `flagged` on its [events line](output-contract.md#events-log) (once `.rco/` exists in the claiming checkout). The weekly count of claims and of claims with a flag:

  ```sh
  jq -s '[.[] | select(.flags != null)] | group_by(.ts | fromdate | strftime("%G-W%V"))
         | map({week: (.[0].ts | fromdate | strftime("%G-W%V")), claims: length,
                flagged_claims: (map(select(.flags > 0)) | length), flags: (map(.flags) | add)})' \
     .rco/events.jsonl
  ```

- **First found in CI or at merge.** An overlap counts here when a pull request's `rco merge-check` lists a branch under "changed on both" or a text conflict, and the pair (the two branches, or their cards) is not in an earlier `flagged` list of the same week. Matching the pair needs the card name or branch of the claim, which the events line carries as `flagged`; the card name of the pull request's side comes from its branch name (`card/<id>-...`). Writing that comparison into a weekly row needs the claim hook and the CI job to record both sides in one place, so it is the mill side's part (a separate mill card), not code in rco.
- **What is not counted yet.** Merge conflicts found by hand, and overlaps between a card that never carried a planned list and anything else: no list means no claim-time flag, and the count says so by the `claims` figure falling short of the cards claimed that week.
