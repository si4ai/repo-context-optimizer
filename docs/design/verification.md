# Verification

Three layers, the same ones the mill uses for its own protocol.

```mermaid
flowchart LR
    V1["1. Is the design right?<br/>SPIN model, verify/spin/"] --> V2["2. Does the code follow it?<br/>map checker, property tests,<br/>history replay"]
    V2 --> V3["3. Is the running code the protocol?<br/>trace conformance, bypass check"]
    V3 -.->|evidence of correctness| V4["smoke tests, exit codes,<br/>timing, cold-agent A/B"]
```

1. **Is the design right?** A SPIN (or TLA+) model of `rco map --preload` with racing merges, a late update, a crash midway, and a rebased history. Properties: the pointer only moves forward (a new SHA must descend from the current one, checked and written in one atomic compare-and-swap); a published pointer always has its Trees; a stale Forest is never shown as current; an update run twice equals one run; no changed module is skipped; every Forest eventually becomes fresh. Status: modelled in `verify/spin/rco_update.pml` (linear history, two modules, two updaters, one crash, one duplicate). The design as first written failed all seven properties; with the four rules above it passes all seven. An eighth property (card 1318) adds a kill after the pointer write followed by a rerun: rco 0.1.6 fails it; 0.1.7 derives the prose queue from staleness and passes it. Rebased history and a lossy store are not modelled yet.
2. **Does the code follow the design, and is the map true?** The map checker takes a repo, a SHA, and a map, and reports each claim as true, false, or missing, with no LLM:
   - Contracts: every function, flag, table, column, and route in a Tree exists at that SHA with that shape, checked by a fresh parse and by real outputs (`--help`, the live schema, the route table). It also reports what the Tree missed.
   - Edges: every depends-on and used-by link matches the import graph at that SHA.
   - Freshness: the map's SHA and module hashes match the code.
   - Prose names: every name the Forest prose cites exists in the Tree.
   - The checker checks itself: maps with planted errors (a removed flag, a renamed column, a missing edge) must all be flagged.
   Alongside it: property tests (Hypothesis) that mirror the model's properties over random edit and merge sequences; a history replay where incremental updates must equal a full rebuild at every SHA of the default branch; and golden fixture repos with known Trees and Forests.
3. **Is the running code the protocol?** A valid protocol means nothing if the code diverges from it or bypasses it. The model says what is allowed; this layer checks that real runs stay inside it, both after an incident (to debug errant behavior) and in flight (to see protocol drift). It has two halves, [divergence](#how-the-events-are-checked-against-the-protocol-divergence) and [bypass](#how-a-bypass-is-found), and a [trigger and effect table](#what-triggers-what). **Status: partly built.** The [events log](output-contract.md#events-log) ships. `rco metrics bypass`, which checked one bypass case, was removed with `rco metrics` in 0.1.9 (card 1399), so no bypass check ships today. Not built yet: the protocol-order replay, the artifact-to-run bypass scan, and the conformance-count command. The mill cards `protocol-trace-conformance` (1311) and `protocol-bypass-scan` (1312) cover the mill's own wake, hold, card and send protocols first.

   The smoke tests, the exit-code contract, timing and budget on the replay, and the cold-agent A/B stay, but they are evidence that RCO is correct, not that it ran when it should have:
   - The zero-config acceptance table, run as smoke tests: each row's expected behavior holds on a fixture repo.
   - The exit-code contract: each command exits 0, 1, 2 or 3 exactly as the [Output contract](output-contract.md#output-contract) says.
   - Timing and budget on the replay: a recorded time limit and `--budget` hold on the history replay.
   - The cold-agent A/B: the only evidence that the map helps.

   None of these shows that a commit was followed by `rco map --preload`, or that an agent loaded the pack before editing. A run can pass all four and the protocol can still be skipped in practice.

`rco map` has no size cap and cuts nothing (card 1388).

### How the events are checked against the protocol (divergence)

A CLI has no daemon, so each run is the whole story. What ships today is one JSON line per run in `.rco/events.jsonl`, a file beside the store, not a table in it:

- `rco map --preload` creates `.rco/events.jsonl` and writes its first line.
- Every later run appends one line, `map` and `diff` included, once `.rco/` exists.
- `--help` and `--version` add no line.
- A `map` or `diff` in a tree with no `.rco/` writes nothing.
- `rco map` and `rco diff` never create a store, so no `rco.db` appears from either.
- Each line holds `cmd`, `exit`, `store` (the pointer sha at the end of the run), `head`, `ms`, `ts`, `run`, `v` and, for `pack`, `for`; the [events log](output-contract.md#events-log) section lists every key, including `for_cut` and a null `cmd` on a usage error.
- There is no `events` table in the SQLite store.
- The log shows that a command ran, not that the protocol ran when it should have: it holds no pointer before the run, and nothing yet compares it with the protocol's allowed order.

Not built yet: the protocol-order replay. It would be a deterministic check, with no LLM, that reads the events and reports any step the protocol forbids, the same way the SPIN model is checked: for example `rco map --preload` runs after each merge to the default branch, the pointer only moves forward, and a pack ran before each code commit (whether the pack was read is not observable). It would run over a time window after an incident, and in flight, where its counts should stay at zero.

The log lives in the working tree's `.rco/`. With the documented `path: .rco` cache the log survives between CI runs; only a fresh checkout without the cache starts empty. Events are per machine.

### How a bypass is found

A CLI cannot see what skips it, because a bypass leaves no event. So the check runs from the artifacts back to the runs. One case shipped until 0.1.9: `rco metrics bypass` listed code commits that no `rco map` run preceded, and said only that a pack ran, not that the agent read it. It was removed with `rco metrics` in 0.1.9 (card 1399). Not built yet, the artifact-to-run bypass scan:

- A map or pack hash that is on disk or in the store with no `rco` run that wrote it means something wrote it without going through the protocol.
- An agent session with no pack run means the agent worked without the map (a run is visible; a read is not).
- A merge to the default branch with no `rco map --preload` event after it means the update trigger did not fire.

The mill has the same two halves for its own protocols: a replay of real traces against `verify/spin/wake.pml` and `holds.pml`, and a static scan for code paths that write protected state without going through the protocol's entry point.

### What triggers what

Each row is a trigger and the effect it must produce. A trigger with no effect is a silent no-op, an effect with no trigger is a bypass, and an effect before its trigger is out of order.

| trigger | required effect | evidence in the events | exists today |
|---|---|---|---|
| A merge lands on the default branch | `rco map --preload` publishes the pointer for that SHA | an `update` line whose `store` is the new pointer | the line is written; the protocol-order replay that compares it is not built. |
| `rco map --preload` starts | The pointer moves forward only, by one compare-and-swap, and only to a complete SHA | the pointer read, then the pointer written | modelled in `verify/spin/rco_update.pml`; the line holds only the pointer at the end, so this is not observed in real runs. |
| An agent session starts on a repo with RCO | A pack run before the agent's first commit | a `pack` line, then the commit | the `pack` line is written (`rco metrics bypass`, removed in 0.1.9, checked it against commits); whether the pack was read, or ran before an uncommitted edit, is not observable. |
| A pack or map file changes | A `rco` run wrote that hash | the hash in a `pack` or `update` line | the log holds no written hash, so the artifact-to-run scan is not built. |

The conformance-count command (forbidden steps, silent no-ops, orphans, out-of-order) **does not exist yet**. When it lands it will be named here, and its zero output on a real window of events becomes the evidence for this layer.
