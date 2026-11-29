# Comparison at rco `8730f35`

Token savings and related measurements at rco git sha `8730f35`, plus language replays measured at other shas. This is the current source for the [support matrix](../support-matrix.md). The previous package comparison is [v0.1.8](v0.1.8-compare.md). These pack numbers have not been redone on current `main` (`ebf039f`, which includes Ruby, CSS and Swift).

Method is unchanged from the 0.1.8 comparison. `rco replay`, tiktoken `o200k_base`, budget 12000. Without rco is the changed code files plus the in-repo files they import (one hop) and the importers of a changed public signature. A commit where rco sends nothing is a tie, never a win. Total saved is both-direction token totals. Median is the per-commit `summary.saved_pct`. W/T/L is win / tie / loss versus reading the files. This is an estimate of reads, not a test of an agent. `rco --version` still prints 0.1.8; every figure is labeled with the rco sha it was measured at, not a release number.

## Pack replay at `8730f35`

| Repo | Head | Commits | Total saved | Median | W/T/L | rco call-site meter |
|---|---|---|---|---|---|---|
| repo-context-optimizer (this repo) | `8730f35` | 149 since 1 Nov 2026 | 62.5% | 62.3% | 121/20/8 | 541/541 |
| the-mill | `f6daf98` | 298 since 1 Nov 2026 | 64.8% | 61.2% | 205/88/5 | 242/242 |
| md2xarticle | `e0eee6f` | 18 since 1 Nov 2026 | 45.2% | 33.0% | 13/5/0 | 24/24 |
| django | `c896b3e` | last 10 | 57.3% | 51.0% | 10/0/0 | 0/0 |
| transformers | `e5bbd1d` | last 10 | 86.3% | 87.6% | 10/0/0 | 1/1 |
| vite (JavaScript, TypeScript) | `7d0c054` | last 10 | 77.4% | 82.5% | 7/3/0 | 2/2 |
| cli/cli (Go) | `aec3808` | last 10 | 83.4% | 33.1% | 10/0/0 | 0/0 |
| ripgrep (Rust) | `3e85c6c` | last 10 | 10.8% | 2.1% | 6/4/0 | 18/18 |
| nvm (shell) | `eb0c8b9` | last 10 | 0% | 0% | 0/10/0 | 0/0 |

Do not mix an all-commit total (the-mill 64.8% over 298) with a same-token total (the-mill 71.1% over the 210 commits where rco sent a pack).

## Losses at `8730f35`

13 commits cost more than reading the files. All 13 follow the same-folder import change (card 1385): the pack follows those imports, the skip no longer fires, and a Forest of related modules can ship. Replay's import graph still disagrees with pack, so part of each loss may be accounting. The 0.1.8 comparison skipped these commits and counted them as ties.

This repo, extra tokens about 3121 each: `96516e5`, `74986c7`, `871a454`. Extra 433, 433, 427, 415, 374: `05fbf1d`, `3cb2e88`, `0506110`, `34bbf5c`, `0a5da37`.

the-mill, extra tokens 3550, 3556, 2214, 3317, 3235: `1ef9501`, `0d7a32d`, `fbd25f2`, `f3a0f82`, `5593586`.

## Same-token comparison at `8730f35`

Commits where rco sent a pack. Totals are rco / aider's map at rco's size / a ctags outline / a grep of the changed names. Imported-file coverage is rco / aider at rco's size / ctags, of the imported files in the without-rco set.

| Repo | n | Total saved | Imported files covered |
|---|---|---|---|
| this repo | 129 | 63.7 / 63.7 / 67.8 / 71.0 | 1612 / 1597 / 1668 of 1684 |
| the-mill | 210 | 71.1 / 71.2 / 71.5 / 73.5 | 2792 / 3184 / 3317 of 5353 |
| md2xarticle | 13 | 49.7 / 49.8 / 51.9 / 47.0 | 175 / 168 / 175 of 175 |
| django | 10 | 57.3 / 57.6 / 59.4 / 68.9 | |
| transformers | 10 | 86.3 / 86.5 / 86.3 / 88.8 | 45 / 109 / 77 of 234 |
| vite | 7 | 78.5 / 78.6 / 78.3 / 85.8 | |
| cli/cli | 10 | 83.4 / 83.3 / 85.2 / 86.6 | |
| ripgrep | 6 | 15.1 / 15.2 / 14.5 / 14.7 | |

ctags and grep borrow rco's import graph and changed-name list, so they show what a cheap format can match once that work exists, not what those tools do alone.

## Call sites at `8730f35`

rco's own call-site meter is 541/541 on this repo and 242/242 on the-mill. That meter is not grep, and it does not close the grep gap.

Line-level grep of changed public names in importers:

| Repo | Commits | Grep hits | Files with a hit | Pack call-site lines | Files where a pack line appeared |
|---|---|---|---|---|---|
| the-mill | 26 | 7162 | 581 | 239 | 219 |
| this repo | 25 | 5402 | 300 | 483 | 210 |

Every pack call-site line was a grep hit. The pack keeps the first use per importer and name.

## Pack timing at `8730f35`

Isolated machine. Packs were byte-identical across default, 1, 4 and 8 workers, and cold versus warm. Seconds, default workers, cold / warm:

| Repo | Cold | Warm |
|---|---|---|
| this repo (`rco pack`) | 1.76 | 0.81 |
| the-mill `0206ca12` | 6.41 | 0.92 |
| django `c896b3e` | 13.49 | 2.96 |
| transformers `04925af0` | 51.57 | 11.11 |

transformers at 8 workers, cold: 39.78 s. The cache is the speedup, not the worker count. Cold 1 / 4 / 8 workers: the-mill 7.61 / 5.34 / 5.05, django 17.1 / 13.0 / 12.9, transformers 57.8 / 40.5 / 39.8, this repo 2.18 / 1.78 / 1.60.

On replay commits (shared box, not isolated), median seconds rco / aider at rco's size / ctags: this repo 0.31 / 0.44 / 0.01, the-mill 2.90 / 1.98 / 0.01, transformers 18.6 / 43.6 / 0.14.

## Language replays at other shas

| Language | Repo | rco sha | Commits | Total | Median | W/T/L | Notes |
|---|---|---|---|---|---|---|---|
| Ruby | rubocop/rubocop `c2d511d` | `11afa3c` (now on `main`) | 317 since 1 Nov 2026 | 38.7% | 33.3% | 313/4/0 | call-site meter 51/51 |
| CSS, CSS-only | mozilla/pdf.js `62f8448` `web/*.css` since 1 Jun 2026 | `39d574ca` vs then-`main` `9dd03c7` (CSS now on `main`) | 39 | 40.1% | 11.5% per commit (26.9% excluding ties) | 24/15/0 | 30.1% is the ratio of median token counts, not the per-commit median |
| CSS, CSS-only | the-mill Wall `*.css` since 1 Nov 2026 | `39d574ca` vs `9dd03c7` | 43 | 0% | 0% | 0/43/0 | whole-commit on those 43 is 7.8% vs 9.3% on then-`main`, both 10/33/0 |
| Swift | Alamofire `d0c82bb` | `14467c9` | last 100 | 56.6% | 70.6% | 91/9/0 | now on `main` (`ebf039f`); not remeasured there; call-site meter 1139/1326, the miss is one over-budget commit `563595b5` |
| Java | guava | `7cbc034` | last 10 (n=9) | 82.6% | 87.8% | 9/0/0 | not rerun at `8730f35` |
| Java and Kotlin, not split | okhttp | `7cbc034` | last 10 | 70.7% | 72.9% | 10/0/0 | call sites 8/24; not rerun at `8730f35` |
| C# | Newtonsoft.Json | `7cbc034` | last 10 | 78.5% | 84.7% | 10/0/0 | not rerun at `8730f35` |
| C# | serilog | `7cbc034` | last 10 | 60.6% | 61.6% | 10/0/0 | not rerun at `8730f35` |
| PHP | laravel/framework | `7cbc034` | last 10 | 62.4% | 74.7% | 10/0/0 | not rerun at `8730f35` |
| SQL, PowerShell | | | | not measured | | | |
| C and C++, COBOL | | | | not measured | | | not in this ship |

Per-language write-ups of the language PRs remain in `lang-*.md` in this folder. Where those use a different commit set or a different summary (for example a language-PR median), this page is the figure the support matrix quotes, labeled with its sha.

## Other commands at `8730f35`

| Command | Result | What it does not show |
|---|---|---|
| `rco diff` vs `git diff`, Python AST only | Caught 1714/1714 contract changes on this repo and 2362/2362 on the-mill. Median tokens 213 vs 3133 vs `--stat` 81 (this repo); 491.5 vs 4682.5 vs 94 (the-mill, 286 of 298 commits with Python changes). Quiet (no contract change) 20 and 38 | Not measured on other languages |
| `rco tree` vs ctags, Python public names | 1576/1576 and 7180/7180. Return types 649/649 vs ctags 159, and 4047/4047 vs 748. Tokens 39230 vs 64899 (this repo, rco all languages vs ctags Python only) and 187595 vs 323529 (the-mill). ctags faster: 0.03 s vs 0.56 s cold / 0.21 s warm (this repo); 0.10 vs 1.33 / 0.45 (the-mill) | Speed favors ctags |
| `rco affected` | On 11 commits of this repo, 24 named test files failed on revert. affected missed 0 named. A path-name baseline missed 9 named. Selected 948/1319 tests (71.9%; median 78.7%; newest four 48.3%). `32d7015` selected every test because golden JSON readers are unknown | Does not show that skipping the rest is safe |
| `rco live` | Correct on an argparse `spin_gate` mutation. `rco pack --help` flags `--budget --for --format --out --repo` were reported missing. `rco --for` and `rco --hooks` were false positives from help text. Does not compare subcommands | Not a passing check of this repo's CLI |
| Agent task success | not measured | No same-task run with and without rco |

## Still in process

- Pack, compare, diff, tree, iso and live numbers are `8730f35`, not current `main` (`ebf039f`).
- Swift is not remeasured on current `main` (`ebf039f`).
- Java, C#, Kotlin and PHP are still the `7cbc034` last-10 runs.
- SQL and PowerShell are not measured.
- No agent-task quality test has been run.
