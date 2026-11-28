# Support matrix

What rco supports today, and what it saves an agent where that has been measured. The README has the short version.

**Status** is one of:

| Status | Meaning |
|---|---|
| shipped | In the released package (0.1.8) and in the code on `main`. |
| partial | Shipped, but resolves only part of what it should. The row says how much. |
| on main | In the code on `main`, listed in the CHANGELOG under Unreleased (0.2.0), not in a release yet. |
| planned | A card exists, no code yet. Target release 0.2.0. |
| fallback | Not a supported language. The file shows by path only. |

A language that ships in the released package is **shipped**, unless on the repo measured only a minority of its files have an import edge and savings stay thin, in which case it is **partial**. Rust is partial: 37 of 105 files on ripgrep (35%) have an edge, replay saved 10.4%, and half the commits are a skip or tie. JavaScript and TypeScript is shipped: 300 of 614 `.ts` files on vite (49%) have an edge, and replay saved 77.8% with 0 losses.

**Token savings** are what `rco replay` reports: tokens an agent would read with rco versus without it, per commit, summed over the commits replayed (tiktoken `o200k_base`, budget 12000). "Without" is the changed files, the in-repo files they import (one hop), and the importers of any file whose public signature changed. It is an estimate, not a measurement of an agent. A commit where rco sends nothing counts as a tie, never a win. Anywhere the table says **not measured**, nobody has run a comparable replay, and no number is implied.

## Languages

| Language | Status | What rco reads | Token savings (measured) | Source |
|---|---|---|---|---|
| Python | shipped | Signatures, import edges | django 58.8%, transformers 86.8% | B |
| SQL | shipped | Schema tables and columns; no import edges | not measured | none |
| JavaScript, TypeScript | shipped | Signatures, import edges (on vite, 300 of 614 `.ts` files have an edge) | vite 77.8% | B |
| Go | shipped | Signatures, import edges (on cli/cli, 495 of 674 non-test `.go` files have an edge) | cli/cli 83.4% (26.1% when importers are not counted; one commit with a very large importer set dominates the first figure) | B |
| Rust | partial | Signatures, import edges (on ripgrep, 37 of 105 `.rs` files have an edge) | ripgrep 10.4% | B |
| shell | shipped | Signatures, import edges | nvm 0%: rco sent nothing on all 10 commits, a tie | B |
| PowerShell | shipped | Same package as shell (`.ps1`) | not measured | none |
| Java | on main | Signatures, import edges | not measured in the 0.1.8 comparison | [Java replay](baseline/lang-java.md) |
| C# | on main | Signatures, import edges | not measured in the 0.1.8 comparison | [C# replay](baseline/lang-csharp.md) |
| Kotlin | on main | Signatures, import edges | not measured in the 0.1.8 comparison | [Kotlin replay](baseline/lang-kotlin.md) |
| PHP | on main | Signatures, import edges | not measured in the 0.1.8 comparison | [PHP replay](baseline/lang-php.md) |
| Ruby (card 1366) | planned | | not measured | none |
| Swift (card 1367) | planned | | not measured | none |
| C and C++ (card 1368) | planned | Header public declarations, best effort | not measured | none |
| CSS (card 1369) | planned | Low value; an A/B comes first | not measured | none |
| COBOL (card 1371) | planned | Fixed and free format, `COPY` and `CALL` edges | not measured | none |
| Any other language | fallback | Path only. On redis (C), `rco replay` exits 2: no code commit to replay. | not measured | none |

The four `on main` languages each have a replay recorded with their language PR. Those runs use their own commit sets, so they are linked, not copied here.

### Dropped languages

None. A dropped language is a deliberate decision: it stays listed here, never deleted, with `dropped_reason` (one line), `evidence` (the replay result), `dropped_on` and `revisit_when`. A language that is listed nowhere on this page is a real gap, and gets added as planned.

## Repo types

| Repo type | Status | What happens | Token savings (measured) | Source |
|---|---|---|---|---|
| Single package | shipped | Modules come from the package layout | not measured as a type; see the repos below | none |
| Monorepo | shipped | Modules come from `rco.toml`, then `package.json` or `Cargo.toml`, then directories | not measured as a type | none |
| Polyglot | shipped | Each language's parser is used where there is one; other files show by path | not measured as a type | none |
| Submodules | shipped | Skipped, with a note in the output | not applicable | `tests/test_acceptance.py` |
| LFS | shipped | LFS pointer files are opaque: not fetched, not parsed as the real file | not applicable | `tests/test_acceptance.py` |
| Empty or no commits | shipped | Empty pack and Tree, exit 0 | not applicable | `tests/test_acceptance.py` |
| Shallow clone | shipped | `rco replay --last 10` ran on shallow clones in the 0.1.8 runs | see the repos below | B |

## Repos measured with 0.1.8

Savings are total tokens saved over the commits replayed. W/T/L is commits where rco won, tied (sent nothing, or the same size) and lost. rco lost on none of the 477 commits: 417 on our three repos and 60 on the six outside repos.

| Repo | Commits | Saved | W/T/L | Median seconds per pack | Source |
|---|---|---|---|---|---|
| repo-context-optimizer (this repo) | 101 | 64.0% | 77/24/0 | 0.87 | A |
| md2xarticle | 18 | 45.5% | 13/5/0 | 0.24 | A |
| the-mill | 298 | 64.9% | 205/93/0 | 6.35 | A |
| django (Python) | 10 | 58.8% | 10/0/0 | 16.6 | B |
| transformers (Python) | 10 | 86.8% | 10/0/0 | 73.1 | B |
| vite (TypeScript, JavaScript) | 10 | 77.8% | 7/3/0 | 3.3 | B |
| cli/cli (Go) | 10 | 83.4% | 10/0/0 | 9.9 | B |
| ripgrep (Rust) | 10 | 10.4% | 5/5/0 | 1.2 | B |
| nvm (shell) | 10 | 0% | 0/10/0 | 0.3 | B |

## Other segments

| Segment | Result | Source |
|---|---|---|
| Commits that import nothing worth outlining | rco sends nothing and the commit is a tie: 24 of 101 (this repo), 5 of 18 (md2xarticle), 93 of 298 (the-mill) | A |
| Wide modules, many imported files | Loses to aider's map at the same size on imported-file coverage: the-mill 2637 vs 3260 of 5353, transformers 29 vs 106 of 234, vite 62 vs 85 of 154 | A, B |
| Commits that change a public signature | Call sites in the pack: this repo 100 of 157, the-mill 16 of 242. A grep for the changed names found 97 of 242 on the-mill | A |
| Big repos | Slower per pack than aider's map: the-mill 6.35 s vs 2.5 s, django 16.6 s vs 5.1 s, transformers 73.1 s vs 36.4 s | A, B |
| Savings against other tools at the same size | A tie. On commits where rco sends a pack, rco, aider's map at the same size and a ctags outline built on rco's graph save within a point of each other (the-mill 71.2%, 71.3%, 71.6%; transformers 86.8%, 86.9%, 86.3%) | A, B |
| Cold-agent task success | not measured. No same-task comparison of an agent with and without rco has been run | none |

## Where the numbers come from

The raw per-repo figures are in [the 0.1.8 comparison](baseline/v0.1.8-compare.md).

- **A**: `rco replay --since 2026-11-01` on our own repos, rco 0.1.8 from PyPI, 2026-11-27 (UTC-8). Every non-merge commit that touches code, at most 50 changed code files per commit, root and deletion-only commits skipped. See [source A](baseline/v0.1.8-compare.md#a-our-repos).
- **B**: `rco replay --last 10` on shallow clones of public repos, heads as cloned on 2026-11-27 (UTC-8), rco 0.1.8 from PyPI. Ten commits per repo is a small sample. See [source B](baseline/v0.1.8-compare.md#b-outside-repos).
- Comparison with aider's map, a ctags outline and grep: the same commits, the same 12000-token budget, tokens counted the same way for every tool. The ctags and grep baselines borrow rco's import graph and changed-name list, so they show what a cheap format can match once that work exists, not what those tools do alone. See [the comparison](baseline/v0.1.8-compare.md#comparison-with-aider-ctags-and-grep).
- `none`: no measurement exists for that row.

To measure your own repo, run `rco replay`. It prints the same figures for your history, and says so plainly when rco does not win.
