# Language measurement (card 1423)

Measured 2026-12-03 (America/Los_Angeles) with the release/0.2.1 code of rco (`rco 0.2.0` with the 0.2.1 merges up to `4db723d`), tiktoken `o200k_base` where tokens are named. This is the first table the language track ranks from. Two of its three columns are measured here; the third, cold-agent tokens, is not (see below).

## Pinned repository set

Each repository is read at the commit in the table, so a rerun compares. Thirteen are public repositories at their default-branch head on the day; the last three are this project's own repositories at the shas the [map-era baseline](map-era-baseline.md) used.

| repository | languages it covers | commit | files | map nodes |
|---|---|---|---|---|
| django | Python | `5b0c26e7f6165433e212b27939e6e7940e0eb471` | 7,105 | 48,126 |
| vite | JavaScript, TypeScript | `c126c33a8bf9d7b7ad0adce2a37d8b434c6a76c3` | 3,026 | 6,863 |
| cli | Go | `fb00869956b14fb178f8d4070138ddd9e37c8f82` | 1,712 | 11,941 |
| ripgrep | Rust | `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` | 231 | 2,659 |
| nvm | shell | `a549731187a17d34f8ecdcf51870f43a669fe123` | 628 | 712 |
| guava | Java | `ba3af32af6c60cbc7c06f670cd7c7fe482f85298` | 3,337 | 37,584 |
| Newtonsoft.Json | C# | `52fa3aef1f2cadcd3a3f874251eddc98d3efbbaa` | 1,176 | 10,052 |
| okhttp | Kotlin (and Java) | `d4cc43bbb1f2182cf350cc11dba27b23c5e17168` | 847 | 8,075 |
| framework | PHP (laravel/framework) | `1b57d01aa866b042a75683bd9ef3517008c632fc` | 3,535 | 46,342 |
| rubocop | Ruby | `f76bbf7e2879be886efc3a7f11640399883bf398` | 2,253 | 8,102 |
| Alamofire | Swift | `e2b7fd322870326a017e5612c99d66862e4256d2` | 573 | 2,375 |
| pdf.js | CSS, JavaScript | `1ddb90f674175e55e1eb453548993e360418e213` | 2,767 | 5,089 |
| redis | C, Tcl (tests) | `ff28c55fcc15a84016b2e5571713406d09b8fc01` | 1,961 | 17,048 |
| repo-context-optimizer | Python, mixed | `c314c203095facfcfccbc580b0c5f34098fd56f9` | 624 | 4,079 |
| the-mill | Python, JavaScript, CSS, SQL, shell | `f6daf9850f8cf3a26df21ceca609a2f8075af7b0` | 1,665 | 16,428 |
| md2xarticle | Python, JavaScript | `21929519d8b84e8ab8500b21e32ade2ad3b9c79a` | 123 | 1,097 |

Files and nodes come from `git ls-tree -r HEAD` and `rco map --list` at that commit. Submodules and LFS pointers are not counted. The set is biased toward the languages rco already supports; the extensions of a language nobody pinned a repository for do not appear.

## 1. Fallback bytes per extension

A file has "no signature node" when `rco map --list` gives it no node other than the file itself or the module node: an agent sees its path (or one module line) and must read the file to learn anything. Summed over the sixteen repositories, code extensions by bytes with no signature node:

| extension | files | bytes | files with no signature node | bytes with no signature node | of those, claimed by an extractor |
|---|---|---|---|---|---|
| `.c` | 504 | 13,247,117 | 504 | 13,247,117 | 504 files |
| `.rb` | 1,810 | 12,227,243 | 796 | 8,369,769 | 796 files |
| `.js` | 1,712 | 12,898,966 | 758 | 5,324,959 | 756 files |
| `.tcl` | 247 | 5,059,454 | 247 | 5,059,454 | 0 files |
| `.java` | 3,323 | 29,787,113 | 766 | 4,144,809 | 766 files |
| `.ts` | 673 | 3,460,679 | 324 | 1,444,683 | 324 files |
| `.mjs` | 98 | 1,474,460 | 58 | 1,252,805 | 58 files |
| `.swift` | 102 | 1,906,691 | 55 | 931,165 | 55 files |
| `.cs` | 951 | 7,298,308 | 97 | 924,472 | 97 files |
| `.go` | 1,133 | 10,398,951 | 113 | 519,466 | 113 files |
| `.php` | 3,212 | 18,721,447 | 268 | 418,233 | 268 files |
| `.kt` | 576 | 4,510,105 | 65 | 324,461 | 65 files |
| `.sh` | 149 | 684,618 | 62 | 320,320 | 62 files |
| `.rs` | 117 | 1,991,679 | 28 | 243,078 | 28 files |
| `.h` | 344 | 2,669,689 | 15 | 64,245 | 15 files |
| `.vue` | 26 | 51,162 | 26 | 51,162 | 0 files |
| `.ps1` | 19 | 57,806 | 12 | 29,248 | 12 files |
| `.sql` | 43 | 542,475 | 6 | 20,675 | 0 files |
| `.svelte` | 7 | 5,931 | 7 | 5,931 | 0 files |
| `.graphql` | 1 | 1,748 | 1 | 1,748 | 0 files |
| `.proto` | 3 | 1,488 | 3 | 1,488 | 0 files |
| `.tsx` | 17 | 16,180 | 7 | 1,157 | 7 files |
| `.py` | 4,390 | 29,195,574 | 3 | 194 | 0 files |
| `.css` | 325 | 1,088,056 | 4 | 149 | 4 files |

Reading the table:

- A file with no top-level declarations (a test file made of `describe` blocks, a script of statements, a config module) is expected to have no signature node. That explains part of `.rb` (rubocop's specs), `.js` and `.mjs` (test and build scripts), and `.c` (the C extractor reads header declarations only, card 1368, so `.c` bodies are module nodes by design). The split between "nothing to outline" and "the extractor missed it" is **not measured** here.
- One case is measured as a miss: `nvm.sh` is 272,216 bytes, 85% of the 320,320 shell bytes in this set, and had no function node at all; see section 3.
- Languages with no extractor appear only as fallback: `.tcl` (redis tests) is the largest at 5.06 MB, then `.vue` (51 KB, 26 files), `.svelte`, `.proto` and `.graphql` (a few KB each). Non-code files (`.pdf`, `.html`, `.json`, `.md`, `.txt`) are the bulk of all bytes and are out of scope for a signature extractor.

## 2. Test-selection misses

Source: the selection fixtures of card 1425 (`tests/fixtures/select/LANG`). Each fixture's failing test files were measured by running its own suite with one mutation applied; `rco tests` is then asked for that mutation and a miss is a failing test file it did not select. Rerun here on the release/0.2.1 code:

| language | test files | mutations | failing test files (measured by running the suite) | missed by rco tests | files selected, summed over mutations (of files x mutations) | mutations that selected everything |
| c | 2 | 7 | 9 | 0 | 14 of 14 | 0 |
| csharp | 4 | 4 | 7 | 0 | 7 of 16 | 0 |
| docker | 3 | 3 | 3 | 0 | 4 of 9 | 0 |
| go | 4 | 4 | 6 | 0 | 8 of 16 | 0 |
| java | 4 | 4 | 7 | 0 | 7 of 16 | 0 |
| js | 4 | 4 | 7 | 0 | 8 of 16 | 0 |
| kotlin | 4 | 4 | 7 | 0 | 16 of 16 | 0 |
| php | 4 | 4 | 7 | 0 | 7 of 16 | 0 |
| python | 4 | 6 | 9 | 0 | 9 of 24 | 0 |
| ruby | 4 | 4 | 7 | 0 | 7 of 16 | 0 |
| rust | 3 | 7 | 8 | 0 | 16 of 21 | 0 |
| swift | 4 | 4 | 7 | 0 | 7 of 16 | 0 |

Total: 55 mutations in 12 languages, 0 misses. Kotlin (16 of 16) and C (14 of 14) select every test file for every mutation, so their zeros are run-everything answers, not narrow ones. shell, PowerShell, CSS and SQL have no fixture because they have no test file pattern. Selection on a real repository's whole suite (the card's wording: "against that repo's full suite") is **not measured**: the fixtures are small by design.

## 3. Why shell showed 0% (measured cause)

The README and support matrix recorded `nvm 0%, every commit a skip` from the old replay command at `8730f35`. Card 1341 describes that replay as printing no pack when the changed files import nothing in the repo; nvm's files import nothing, which fits every commit being a skip. The replay command is gone, so this cause is read from the cards and the old record, not rerun.

The same repository under the current command has a second, separate problem, found by running it:

- `rco baseline --last 10` on nvm `a549731` (6 commits measured) counted **451** tokens for rco and **203,410** for grep. The 99.8% saving is an empty outline: `rco map --list function` gave 0 function nodes in `nvm.sh` (7,637 lines, 162 functions).
- Three things in that one file made the scanner read it at the wrong brace depth, each shown by a one-line repro and fixed on the card's pull request: the whole file is one `{ ... }` group (so every function is at depth 1); a string holding a command substitution with its own quotes (`"$(a "$b" 'c')"`) ended early; and a case pattern with an escaped quote (`*\'*`) opened a string.
- With the fix, `nvm.sh` has 162 function nodes and the same ten-commit run counts **19,099** tokens for rco against the same 203,410 for grep (90.6% fewer), with the same six commits.

## 4. Cold-agent tokens: not measured

The card says to use the task-cost measurement of card 1418 (`rco baseline --tasks`). That pull request (#218) is open and its task set is five fixed tasks on rco's own history, so there is no per-extension cold-agent figure yet. No figure is given here. Until it exists, language ranking can use sections 1 and 2 only: they point at Tcl (5.06 MB of fallback in the pinned set, all of it redis's test suite) and at Vue, Svelte, Proto and GraphQL (small in this set, but their planned cards 1426 to 1428 need a repository where they are common to measure).
