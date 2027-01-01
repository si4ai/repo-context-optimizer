# SPIN model of `rco map --preload` (was `rco update`), lazy fill and `rco map --clear`

On a card pull request, a merge-queue entry, or a push, CI runs this model in the `protocol_conformance` job only when a protocol path changed (`verify/spin/**`, the publish-protocol code and the files it reads through, `src/rco/commands/map.py`, `src/rco/core/gitread.py` and `src/rco/core/build.py`, its property tests, or a change to the protocol jobs or their wiring in `.github/workflows/ci.yml`; a workflow edit that leaves those alone, such as a shared-workflow pin bump, does not select it); the `protocol_select` job decides, and `ci_gate` counts a skip as green only when no protocol path changed (card 1633). Validator also runs it once per fold, as part of the Pass, via `verify/validator/spin_gate.py` in the `readme_ledger` job (a pull request from `release/**` into `main`, or `workflow_dispatch`).

This is a model of the publish protocol described in `../../docs/design/`, in the files `fingerprints.md`, `incremental-update.md` and `verification.md` (the sections "Fingerprints", "Incremental update after each merge" and "Verification" of the old README). The protocol was first modelled before any code existed; its code is now `src/rco/core/update.py`.

Card 1403 folds `rco update` into `rco map --preload` (same work: publish the Trees of a commit, move the named pointer, drain the prose queue) and adds `rco map --clear`. Cards 1388 and 1403 make plain `rco map` fill missing Trees lazily on read, without moving a pointer. In this model the process that publishes is called the preloader. P1 to P8 below check the preload protocol, and the map cells (section "map --preload, --clear and lazy fill" below) add a `rco map` reader and `--clear` (P9 to P12).

- `rco_update.pml`: the model. It keeps its file name because `verify/validator/` reads it by path. Variants are chosen with `-D` switches (`GUARD`, `TOUCH`, `STALE`, `QAFTER`, for property 8 `PCRASH` and `QFROM`, and for the map cells `NU`, `PROSE`, `READER`, `LAZY`, `CLEAR`, `TXCHECK` and the mutant switches), and the property with `-DPROP=n`.
- `run.sh`: runs every property against every variant. Safety properties use `spin -a`, `gcc -DSAFETY`, `./pan`, and then `-DREACH ./pan -i` to get the shortest trail. Liveness properties use `gcc` and `./pan -a`. It writes `results/summary.txt` and `results/<variant>-P<n>/` (`pan.log` plus `trail-events.txt` for each failure). Each cell is compared to the results table below; the script exits nonzero when any cell differs, or when spin or the C compiler fails.
- `results/summary.txt` holds P1 to P8, the set `verify/validator/spin_gate.py` gates. `results/map-summary.txt` holds the map cells.
- Tool: Spin Version 6.5.1 (20 December 2019).

## What is modeled

- **Default branch:** a linear history, sha0 to sha1 to sha2 to sha3. "NEW descends from P" (`git merge-base --is-ancestor P NEW`) is therefore `NEW >= P`.
- **Two modules, m0 and m1:**

  |    | sha0 | sha1 | sha2 | sha3 |
  |----|------|------|------|------|
  | m0 | c0   | c1 (contract change) | c1 | c1 |
  | m1 | c0   | c0   | c1 (internal change, same TreeHash) | c2 (contract change) |

- **Merger:** queues job `OLD->NEW` for each merge. It can also re-deliver one earlier job at any later point, which models a duplicate run such as a webhook retry alongside CI.
- **Two concurrent preloaders** (`rco map --preload`, `rco update` until card 1403)**:** they can interleave in any order, so updates race and old updates can finish late. Each one runs these steps:
  1. Map the changed modules.
  2. Re-extract their Trees into the content-addressed store.
  3. Mark the Forest stale and queue a prose rewrite when the TreeHash changed, or copy the Forest forward when it didn't.
  4. Write the `commit SHA -> module hashes` index entry.
  5. Write the pointer last.

  A preloader can crash at any step before the pointer write (at most one crash per run).
- **One asynchronous Forest prose rewriter:** it reads the pointer, writes prose for that SHA's TreeHash, and clears the stale flag.

Variants:

| name | pointer write | modules touched | Forest stale | prose rewrite queued |
|---|---|---|---|---|
| **a** | naive: write if the value's index (hash) checks out (current README) | `git diff OLD NEW` only (README) | stored flag (README step 5) | in step 5, before the pointer write (README) |
| **b** | guarded, check then write: is-ancestor check, then a separate write | diff only | stored flag | before |
| **b-cas** | guarded, atomic: check and write as one compare-and-swap | diff only | stored flag | before |
| **fixed** | atomic guard | diff, **plus every module of NEW checked against the store** before the pointer write | **derived at read time:** Forest's TreeHash != Tree's TreeHash | **after** the pointer write |

## Results

These are from a full run of `./run.sh`. "States" is the number of states stored by the plain run; a failing run stops at the first error.

Last run: 2027-01-01 against `release/0.5.0` at `4464fd4`, with Spin 6.5.1, 51 checks, every one as expected (24 PASS, 27 FAIL, each matching its expectation), exit 0, and the same state counts as the recorded results.

| property | a | b | b-cas | fixed |
|---|---|---|---|---|
| P1 pointer only moves forward | **FAIL** (2,067) | **FAIL** (2,385) | PASS (11,741,702) | PASS (6,317,937) |
| P2 published pointer has its Trees in the store | **FAIL** (146,110) | **FAIL** (176,314) | **FAIL** (122,070) | PASS (6,614,060) |
| P3 stale Forest never shown as current | **FAIL** (244) | **FAIL** (250) | **FAIL** (244) | PASS* (6,348,880) |
| P4 a duplicate run gives the same final state as one run | **FAIL** (2,142) | **FAIL** (2,462) | PASS (3,292,270) | PASS (2,425,936) |
| P5 no changed module skipped (after all updates finish) | **FAIL** (87) | **FAIL** (91) | **FAIL** (87) | PASS (361,769) |
| P6 liveness: pointer reaches the latest SHA and stays there | **FAIL** (3,268) | **FAIL** (3,898) | PASS (16,483,486) | PASS (8,498,083) |
| P7 (extra) liveness: every Forest eventually fresh | **FAIL** (385) | **FAIL** (393) | **FAIL** (385) | PASS (4,477,255) |

\* Under `fixed`, P3 holds by construction, because "shown as current" is defined as "Forest TreeHash == Tree TreeHash". That is the point of the fix: the pack computes staleness instead of trusting a flag.

Ablations: each row starts from b-cas and adds one fix, to show which fix closes which property.

| variant | P1 | P2 | P3 | P4 | P5 | P6 | P7 |
|---|---|---|---|---|---|---|---|
| b-cas + check every module | PASS | PASS | FAIL | PASS | PASS | PASS | FAIL |
| b-cas + derived staleness | PASS | FAIL | PASS | PASS | FAIL | PASS | FAIL |
| b-cas + queue the rewrite after the pointer | PASS | FAIL | FAIL | PASS | FAIL | PASS | PASS |

So each of the three extra fixes is needed, and each one closes exactly the properties listed.

### A kill after the pointer write (card 1318)

The variants above crash only before the pointer write. Card 1318 found a kill between the pointer write and the prose queue in the real `rco update`, which SPIN never saw. Two switches model it, and the default builds are unchanged (same state counts as before):

- `PCRASH=1`: an updater can also crash after the pointer write, before it queues prose rewrites.
- `QFROM`: what the queue after the pointer write holds. `1` is rco 0.1.6 (`src/rco/core/update.py` before card 1318): modules whose TreeHash differs between the pointer this update replaced and NEW, and nothing when NEW was already published. `2` is the card 1318 fix: every module of NEW with no prose for its TreeHash and not queued yet, also when NEW was already published.

P8 adds one more step: once every update has finished (one may have crashed), the operator runs `rco update` again for the latest SHA. P8 is liveness: after that rerun finishes, every Forest becomes fresh and stays fresh. Bounds: 3 merges, 2 updaters, at most 1 crash anywhere, 1 duplicate, then the rerun.

| variant | flags on top of fixed | P8 |
|---|---|---|
| **code010** | `PCRASH=1 QFROM=1` (rco 0.1.6) | **FAIL** (1,636,281) |
| **code1318** | `PCRASH=1 QFROM=2` (card 1318) | PASS (28,582,084) |

Counterexample, code010: the update for sha1 writes the pointer and is killed before it queues m0's rewrite. Every later update diffs from a pointer that already shows sha1, so none of them queues m0, and the rerun finds sha3 already published and queues nothing. m0's Forest stays at its sha0 TreeHash for good. That is the same trail as `test_kill_then_rerun[queue]` in `tests/core/test_update_process.py`. The fix derives the queue from staleness (rule 3), so any later run repairs it.

The bounds are 3 merges, 2 modules, 2 updaters, at most 1 crash and at most 1 duplicate. P4 and P7 run with no crashes, and P5 runs with no duplicates. No run hit a depth or memory limit.

## Counterexamples in plain words

The shortest trail for each failure is in `results/<variant>-P<n>/trail-events.txt`.

- **P1, variant a (late finisher):** the update for sha1 does its work and pauses just before the pointer write. Meanwhile the update for sha2 finishes and sets the pointer to sha2. The sha1 update then wakes up and writes sha1, so the pointer has moved backwards. The naive hash check passes because sha1's index really is valid. It's just old.
- **P1, variant b (check then write isn't enough):** both updaters run the is-ancestor check while the pointer is still sha0, and both pass. The sha2 update writes first, then the sha1 update writes over it with its stale "yes". The guard only works if the check and the write happen as one atomic step, which is variant b-cas. That needs a compare-and-swap or conditional write in the storage backend, such as `git update-ref NEW OLD`, an atomic rename with a check, or a database conditional update.
- **P2, variants a, b and b-cas (trees not done for every module):** while the sha1 update is still extracting m0, the sha2 update runs. Its diff (sha1 to sha2) touches only m1, so it stores m1's Tree and publishes sha2. The pointer now names sha2, but m0's Tree for sha2 (content c1) isn't in the store yet. No crash is needed for this. The fix is to check every module hash of NEW against the store before the pointer write, which is a cheap `rev-parse` per module, and extract any that are missing. The diff only decides which modules get re-extracted first.
- **P3, variants a, b and b-cas (stored stale flag):** the same race as P2. The sha2 update's diff doesn't include m0, so it never marks m0's Forest stale. The pointer moves to sha2, where m0's contract differs from what its Forest describes, but the flag still says it's fresh. A second trail shows the rewriter's version of the same problem: it reads the pointer at sha0 and the pointer moves to sha1. The rewriter then writes prose for the old Tree and clears the stale flag. The fix is for `rco pack` to derive staleness by comparing the Forest's TreeHash with the Tree's TreeHash. ForestHash already contains TreeHash, so the data is there.
- **P4, variants a and b:** in the shortest trail, an old update (sha1) finishes after sha3 and leaves the pointer at sha1, so the final state differs from a single run. The duplicate itself is harmless: the store and the index are content-addressed sets. Once the pointer write is an atomic forward-only CAS, P4 passes.
- **P5, variants a, b and b-cas (crash loses a module):** the sha1 update crashes before extracting m0. Later updates diff sha1 to sha2 and sha2 to sha3, which never touch m0. All updates finish and the pointer reaches sha3, but m0's Tree for c1 was never built. Checking every module against the store (the P2 fix) also closes this.
- **P6, variants a and b:** the update for sha3 sets the pointer to sha3, then the late sha2 update overwrites it with sha2. No further work is queued, so the pointer stays behind forever.
- **P7, variants a, b and b-cas (Forest never refreshes):** the rewrite for m1 is queued in step 5, before the pointer write. The rewriter takes it while the pointer is still sha2 and writes prose for the old TreeHash. Then the pointer moves to sha3, and nothing re-queues m1, so its Forest stays stale for good. Queuing the rewrite after the pointer write fixes this, because the rewriter then always reads a pointer at least as new as the change.

## Note on fairness (P6, P7, P8)

`run.sh` runs the liveness checks with `./pan -a` and without `-f`. Every process here does a bounded amount of work, so the only infinite runs are the stutter once everything has finished, and weak fairness holds on them trivially. With `-f`, SPIN 6.5.1 drops that final stutter and reported PASS on variant a even though a concrete run ends with the pointer behind (checked by hand). Using `-f` would hide real failures.

## Limits

- The history is linear. Rebased or force-pushed history, which the README's Verification section lists, isn't modeled. The next step would add a non-descendant SHA and check that the guard refuses it.
- Apart from `rco map --clear` (map cells only), the store and the index are modeled as never losing data, and partial writes inside one Tree aren't modeled.
- The debounced rewrite is modeled as one queue entry per contract change. Debouncing would only merge entries.
- Each pack read is atomic. A pack that reads the pointer and the Forest in separate steps would need a snapshot read, such as the Forest keyed by SHA.

## map --preload, --clear and lazy fill (cards 1388, 1403)

Last run: 2027-01-01 against `release/0.5.0` at `4464fd4`, with `./run.sh` and Spin 6.5.1: 27 checks, every one as expected (20 PASS, 7 FAIL), exit 0. The results are in `results/map-summary.txt`.

What these cells add to the preload model:

- **One `rco map` reader** of a merged SHA (any of sha1 to sha3, chosen nondeterministically). It reads the sha index, then each Tree in its own step, as `_map_from_store` in `src/rco/core/pack.py` does. Any miss means it builds the map from git.
  - `LAZY=0` is the code on `release/0.1.9`: the reader writes nothing.
  - `LAZY=1` is the lazy fill from cards 1388 and 1403 (design target, code pending): a reader that built from git saves the missing Trees, then the sha index. It never moves a pointer.
- **One `rco map --clear`** (`CLEAR=1`, card 1403, design target, code pending 1403). It runs at any point and deletes the Trees, the index, the prose and the pointer. The pointer value 255 in trails means "no pointer". `--clear --preload` is the interleaving where the clear runs first. It isn't a separate cell.
- **`TXCHECK`:** `0` is the preload code on `release/0.1.9`. It checks that every Tree of NEW is in the store once, before the index write, and doesn't re-check at the index write or the CAS. `1` is a proposed fix: the index write and the pointer CAS each run in one transaction that first checks NEW's Trees are stored. A preload that finds them gone re-extracts them, and a lazy fill skips the index.
- The bounds are 3 merges, 2 modules, **1 preloader** (2 preloaders with a reader and a clear ran out of memory at 8 GB; preloader races are covered by P1 to P8), at most 1 crash and 1 duplicate (P4: no crash). There's no prose rewriter (`PROSE=0`), since P9 to P12 don't read prose. Prose after a kill is P8.

Properties:

- **P9:** a map read never returns a map that is missing a module of its SHA.
- **P10:** the pointer only ever names a SHA that a preload CAS published. Lazy fill and `--clear` never point it at a SHA.
- **P11** (no clear)**:** once a map read of a SHA finishes, that SHA's Trees are in the store, which is the lazy fill.
- **P12:** the sha index never names a Tree that the store lacks.
- P1, P2 and P4 are rerun with the reader. P2 now reads "the pointer is absent or its Trees are stored". Under `GUARD=2`, P1 holds by construction, because the CAS is the forward check. After a clear, the pointer is absent and the next preload of any SHA sets it again, which is fine for a cache.

| variant | flags | P1 | P2 | P4 | P9 | P10 | P11 | P12 |
|---|---|---|---|---|---|---|---|---|
| `code019` | reader `LAZY=0`, no clear (code on release/0.1.9) | PASS (442,818) | PASS (442,818) | PASS (127,549) | PASS (442,818) | PASS (447,687) | **FAIL** (6) | PASS (442,818) |
| `design_noclear` | `LAZY=1 TXCHECK=1`, no clear | PASS (1,024,522) | PASS (1,024,522) | PASS (309,718) | PASS (1,024,522) | PASS (1,034,145) | PASS (1,113,233) | PASS (1,024,522) |
| `design` | `LAZY=1 TXCHECK=1 CLEAR=1` | PASS (5,882,161) | PASS (5,882,161) | - | PASS (5,882,161) | PASS (5,939,092) | - | PASS (5,882,161) |
| `clear_on_019` | `LAZY=1 TXCHECK=0 CLEAR=1` (clear next to the 0.1.9 preload) | - | **FAIL** (414,585) | - | PASS (8,591,404) | PASS (8,678,671) | - | **FAIL** (363,652) |
| `mut_partial` | `design` + `RPARTIAL=1` | - | - | - | **FAIL** (1,431,009) | - | - | - |
| `mut_lazyptr` | `design` + `LAZYPTR=1` | - | - | - | - | **FAIL** (20) | - | - |
| `mut_lazyorder` | `design` + `LAZYORD=1` | - | - | - | - | - | - | **FAIL** (11) |
| `mut_clearsplit` | `design` + `CLEARATOM=0` | - | **FAIL** (5) | - | - | - | - | - |

"-" means the cell isn't run. P4 and P11 assume no clear: a clear legitimately empties the store, so they're run without one. Each mutant fails the property it targets, so P2, P9, P10 and P12 aren't tautologies of the model. For P11, `code019` itself is the failing witness.

The shortest trail for each failure is in `results/<variant>-P<n>/trail-events.txt`:

- **code019 P11 (drift: no lazy fill on release/0.1.9):** a map at sha3 before any preload of sha3 builds from git and saves nothing. The output is still correct, but the store stays cold until a preload. Card 1403 says "plain `rco map` keeps lazy fill (1388)", but `pack.pack` on `release/0.1.9` says "else build from git, writing nothing".
- **clear_on_019 P2 (clear against the 0.1.9 preload code):** the preload for sha1 stores its Trees, passes the Trees check and writes the index. Then a clear deletes everything, including the pointer. The preload's CAS from "no pointer" to sha1 succeeds, so the pointer names sha1 while its Trees are gone. In the code, a later `rco map --preload` of the same SHA returns "already published" at the top of `update()` and never rebuilds the Trees. Only a lazy fill or another clear repairs it. With `TXCHECK=1` (`design`), P2 passes.
- **clear_on_019 P12:** the same race on the index. A lazy fill (or a preload) saves one Tree, a clear runs, and the index is then written over a store that is missing a Tree. `_map_from_store` tolerates this, because it falls back to git, so the cost is a cold cache, not a wrong map.
- **mut_partial P9:** the reader reads sha1's index, a clear runs, and the reader's Tree reads miss. Without the fall-back to git, the map would lack a module. The fall-back in `_map_from_store` ("incomplete in this store: build from git instead") is what keeps P9 true.
- **mut_lazyptr P10:** a reader that publishes the SHA it read moves the pointer to sha3, which no preload has published.
- **mut_lazyorder P12:** a lazy fill that writes the index before its Trees exposes an index entry whose Trees aren't stored.
- **mut_clearsplit P2:** a clear that deletes the Trees before the pointer leaves the pointer naming sha0 with no Trees. The clear must be one transaction, or at least delete the pointer first.

### Code alignment on release/0.1.9

- **What matches the code:** the preload work (`src/rco/core/update.py`: check every module, index, forward-only CAS, queue after the CAS, queue derived from staleness) is variant `fixed`/`code1318`, under its old command name `rco update`. Plain `rco map` reads the index and then each Tree, falls back to git on any miss (P9), and never writes the pointer (P10). Without a clear, the index never names a missing Tree (P12, `code019`).
- **What drifted from the decided design:** plain `rco map` doesn't lazy-fill (P11 FAILs on `code019`). `rco update` is still a command, and `rco map --preload` and `--clear` don't exist yet (card 1403).
- **Design target, code pending 1403:** `--clear` and lazy fill. With the 0.1.9 preload, a concurrent clear can leave the pointer naming a SHA without Trees, and a re-preload then won't repair it (`clear_on_019` P2). The modelled fix is that the index write and the CAS re-check NEW's Trees in the same transaction (`TXCHECK=1`), and that the clear is one transaction.
- **What is not modelled:** more than one pointer name (`--clear` without `--name` deletes all of them, and the model has one). `--clear` racing with a second preloader (the bounds above). Prose freshness with a clear. The `rco update` usage error.

## Forest freshness

```mermaid
stateDiagram-v2
    [*] --> Fresh
    Fresh --> Fresh: merge, TreeHash unchanged (copy Forest forward)
    Fresh --> Stale: pointer moves to a SHA whose TreeHash differs (derived: Forest TreeHash != Tree TreeHash)
    Stale --> Queued: rewrite queued AFTER the pointer write
    Queued --> Queued: more merges in the debounce window (one rewrite per module)
    Queued --> Fresh: rewriter reads pointer, writes prose for its TreeHash
    Queued --> Stale: pointer moved again during the rewrite (still derived stale, re-queued by that update)
```

## Pointer movement (fixed variant)

```mermaid
stateDiagram-v2
    [*] --> sha0
    sha0 --> sha1: CAS(sha1 descends from sha0) and every module of sha1 stored
    sha0 --> sha2: CAS ok (update for sha2 finished first)
    sha1 --> sha2: CAS ok
    sha1 --> sha3: CAS ok
    sha2 --> sha3: CAS ok
    sha0 --> sha3: CAS ok
    sha3 --> sha3: late or duplicate update for sha1 or sha2: CAS refused, no-op
    sha2 --> sha2: late update for sha1: CAS refused
    note right of sha3: crash before the pointer write leaves the pointer unchanged, and the next update re-checks every module
```
