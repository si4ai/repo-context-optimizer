# Support matrix

What rco supports today, and what it saves an agent where that has been measured. The README has the short version.

**Status** is one of:

| Status | Meaning |
|---|---|
| shipped | In a release (0.2.0, or 0.2.1 from release/0.2.1), then the package and `main`. |
| partial | Shipped, but resolves only part of what it should. The row says how much. |
| on main | In the code on `main`, not in a release yet. No language is in this state for 0.2.1. |
| open PR | Code exists on a pull request, not on `main`. |
| planned | A card exists, no code yet. |
| fallback | Not a supported language. The file shows by path only. |

A language that ships in the released package is **shipped**, unless on the repo measured only a minority of its files have an import edge and savings stay thin, in which case it is **partial**. Rust is partial: on the 0.1.8 run, 37 of 105 files on ripgrep (35%) had an edge, and at `8730f35` replay saved 10.8%, with 6/4/0. JavaScript and TypeScript is shipped: on the 0.1.8 run, 300 of 614 `.ts` files on vite (49%) had an edge, and at `8730f35` replay saved 77.4% with 7/3/0.

**Token savings** are what the replay command (renamed `rco baseline` in 0.1.9, with a narrower unit) reported: tokens an agent would read with rco versus without it (tiktoken `o200k_base`, budget 12000). "Without" is the changed files, the in-repo files they import (one hop), and the importers of any file whose public signature changed. It is an estimate, not a measurement of an agent. A commit where rco sends nothing counts as a tie, never a win. Total saved is both-direction token totals. W/T/L is win / tie / loss versus reading the files. Anywhere the table says **not measured**, nobody has run a comparable replay, and no number is implied. Every figure names the rco git sha it was measured at. Pack figures at `8730f35` have not been redone on current `main`.

## Languages

| Language | Status | What rco reads | Token savings (measured) | Source |
|---|---|---|---|---|
| Python | shipped | Signatures, import edges | django `c896b3e` last 10: 57.3% total, 51.0% median, 10/0/0. transformers `e5bbd1d` last 10: 86.3% total, 87.6% median, 10/0/0. At `8730f35` | C |
| SQL | shipped | Schema tables and columns; no import edges | not measured | none |
| JavaScript, TypeScript | shipped | Signatures, import edges (on vite, 300 of 614 `.ts` files had an edge on the 0.1.8 run) | vite `7d0c054` last 10: 77.4% total, 82.5% median, 7/3/0. At `8730f35` | C |
| Go | shipped | Signatures, import edges (on cli/cli, 495 of 674 non-test `.go` files had an edge on the 0.1.8 run) | cli/cli `aec3808` last 10: 83.4% total, 33.1% median, 10/0/0. At `8730f35`. Median and total diverge | C |
| Rust | partial | Signatures, import edges (on ripgrep, 37 of 105 `.rs` files had an edge on the 0.1.8 run) | ripgrep `3e85c6c` last 10: 10.8% total, 2.1% median, 6/4/0. At `8730f35` | C |
| shell | shipped | Signatures, import edges | nvm `eb0c8b9` last 10: 0%, 0/10/0, every commit a skip. At `8730f35` | C |
| PowerShell | shipped | Same package as shell (`.ps1`) | not measured | none |
| Java | shipped | Signatures, import edges | guava last 10 (n=9): 82.6% total, 87.8% median, 9/0/0. At `7cbc034`, not rerun at `8730f35` | C, [Java replay](baseline/lang-java.md) |
| C# | shipped | Signatures, import edges | Newtonsoft.Json last 10: 78.5% total, 84.7% median, 10/0/0. serilog last 10: 60.6% total, 61.6% median, 10/0/0. At `7cbc034`, not rerun at `8730f35` | C, [C# replay](baseline/lang-csharp.md) |
| Kotlin | shipped | Signatures, import edges | okhttp last 10 is Java and Kotlin together, not split: 70.7% total, 72.9% median, 10/0/0, call sites 8/24. At `7cbc034`, not rerun at `8730f35` | C, [Kotlin replay](baseline/lang-kotlin.md) |
| PHP | shipped | Signatures, import edges | laravel/framework last 10: 62.4% total, 74.7% median, 10/0/0. At `7cbc034`, not rerun at `8730f35` | C, [PHP replay](baseline/lang-php.md) |
| Ruby | shipped | Signatures, import edges | rubocop/rubocop `c2d511d`, 317 commits since 1 Nov 2026: 38.7% total, 33.3% median, 313/4/0. At `11afa3c` | C, [Ruby replay](baseline/lang-ruby.md) |
| CSS | shipped | Top-level selectors, at-rules and `:root` custom properties; `@import` / `url()` edges | pdf.js `62f8448` `web/*.css` since 1 Jun 2026, CSS-only, n=39: 40.1% total, 11.5% per-commit median (26.9% excluding ties), 24/15/0. the-mill Wall `*.css` since 1 Nov 2026, CSS-only, n=43: 0%, 0/43/0. At `39d574ca` vs then-`main` `9dd03c7`. CSS ships in 0.1.9. 30.1% is the ratio of median token counts, not the per-commit median | C, [CSS replay](baseline/lang-css.md) |
| Docker | shipped in 0.2.0 | Dockerfiles (stages, base images, COPY/ADD, RUN, ARG/ENV, ENTRYPOINT/CMD) and Compose files (services, build, image, depends_on; `x-` anchors and merge keys since 0.2.1); edges: COPY/ADD sources, Compose build to its Dockerfile, `env_file`, `include`, `extends`. `rco tests`: every test when CI, the top-level Makefile or a test file uses containers, else the readers | docker/awesome-compose `2fee7d3`, 121 commits that touch a Docker file, Docker only: 18.0% (median of arms), 0.0% per-commit median (65 ties), 29.8% without ties, 43/13/65. The 70.9% total is inflated by directory COPY sources. At `8730f35` plus `0b2fd01`'s lang/docker | [Docker replay](baseline/lang-docker.md) |
| Protocol Buffers | shipped in 0.2.1 | package, import, options, message fields, enums, services and rpcs; `import` edges; a change selects tests through generated stubs, or every test when no other language reaches it | feast-dev/feast `1c6641b`, 30 commits that touch a `.proto` or `.pyi`: 66.0% total, 87.7% median (3.8% / 0.0% before), 22/0/8 run-all after vs 1/0/29 before. At `1c6641b36` | [Protobuf replay](baseline/lang-proto.md) |
| GraphQL | shipped in 0.2.1 | top-level type, input, query, mutation and fragment by name; `#import` edges; graphql-codegen outputs link schema and documents; test selection as for Protocol Buffers | not measured on a public repo; zero misses on the selection fixture | [Protobuf replay](baseline/lang-proto.md) |
| Stub files (`.pyi`) | shipped in 0.2.1 | Python members; edges beside the `.py`, or alone for a compiled module; a type-checker test links every `.pyi` | numpy/numpy `660310c`, 30 commits that touch a `.pyi`: 4.2% total, 1.1% median (0.0% before), 25/0/5 run-all after vs 0/0/30 before. At `660310cc4d`. Low because a mypy test links every stub file | [Protobuf replay](baseline/lang-proto.md) |
| Vue, Svelte and Astro | shipped in 0.2.1 | `<script>` blocks and Astro frontmatter through the JS/TS scanner: exports, plus a `component` node with props and events; edges: script imports, `src=` blocks, `<style>` `@import`. `rco tests` against `vitest related`: element-plus `8eb137f`, 30 `.vue` files, misses 121 test files before (12 probes; 4 ran all), 0 after; skeleton `d1739ef`, 25 `.svelte` files, 700 before, 0 after; starlight's unit tests import no `.astro` file | component files only, since 1 Jun 2026: element-plus `8eb137f` n=53, 30.3% (median of arms and per-commit median), 41.9% total, 51/2/0; starlight `9fdf3d3` n=50, 12.8% (median of arms), 8.6% per-commit median, 42/0/8; skeleton `d1739ef` n=13, 4.5% (median of arms), 7.3% per-commit median, 11/0/2. The Docker replay's method at `8730f35` plus lang/sfc (style edges off) | none |
| Terraform, OpenTofu | shipped in 0.2.1 | Variables, outputs, module calls, resources, data, locals, required providers, `terraform test` runs; edges: references to the declaring file of the same module, local module sources, `${path.module}` files, a test file to its module. `rco tests`: `*.tftest.hcl` test files that reach the change; every test when Terratest, kitchen-terraform or Python `tftest` drive it | terraform-aws-modules/terraform-aws-eks `25c846a`, 142 commits since 1 Jan 2024, Terraform only: 60.8% median of arms, 47.7% per-commit median, 49.4% total, 137/0/5. aws-ia/terraform-aws-vpc `afe3b07`, 280 commits: 57.1% median of arms, 29.4% per-commit median, 52.1% total, 205/11/64. At `8730f35` with Terraform grafted on | C, [Terraform replay](baseline/lang-terraform.md) |
| Swift | shipped | Signatures, import edges | Alamofire `d0c82bb` last 100: 56.6% total, 70.6% median, 91/9/0. At `14467c9`. Ships in 0.1.9 (PR #140); not remeasured there | C |
| C and C++ | shipped in 0.2.1 | Header declarations (functions, classes and their public members, structs, enums, typedefs, macros), best effort; edges: `#include` (beside the file, then the include directories CMake, Makefile `-I` or meson name, then `include/` and `src/`), a header's same-stem source, the files one CMake command builds, a test's non-test sources beside it. `rco tests`: every test when CI, the top-level Makefile or a test file runs a script suite | token savings not measured. Test selection: fmtlib/fmt `50ba042`, newest 120 non-merge commits: 0 misses against a link-level truth (each test binary's objects and their headers), 98 narrowed, 14 run all, 8 none; release/0.2.1 `c082ebd` had 28 false skips there | [C and C++ selection](baseline/lang-c.md) |
| COBOL | shipped in 0.2.1 | Fixed and free format (a `>>SOURCE` directive, else guessed from the columns), continuation lines, `*` and `*>` comments. Tree: each program (`PROGRAM-ID`, nested programs, `USING`/`RETURNING`), its sections and paragraphs, `ENTRY` points, level 01 and 77 data items with their PIC. Edges: `COPY` (the including directory, then `cpy`/`copy`/`copybook(s)`/`copylib`/`inc` directories, then a unique name; `REPLACING` is ignored), `CALL "literal"` and `EXEC CICS LINK`/`XCTL PROGRAM('literal')` through the `PROGRAM-ID` index, else the file stem. A dynamic `CALL` and system routines add no edge. `rco tests`: the tests that read the file; every test when CI or a test file runs `cobolcheck`, `zunit`, `runtest`, `bats`, `pytest` or `prove` | Tokens, changed COBOL files read whole against rco's outlined parts (tiktoken o200k_base): aws-samples/aws-mainframe-modernization-carddemo `59cc6c2`, 7 commits (its 32-commit clone: the only ones that change a COBOL file): 76.5% median of arms, 7 better, 0 worse; openmainframeproject/cobol-programming-course `780b1c9`, 66 commits: 44.4%, 56 better, 10 worse. Selection: a gcc-style fixture built and run with cobc, 10 mutations, 0 misses, 13 of 30 test runs selected | [COBOL replay](baseline/lang-cobol.md) |
| Any other language | fallback | Path only. | not measured | none |

### Dropped languages

None. A dropped language is a deliberate decision: it stays listed here, never deleted, with `dropped_reason` (one line), `evidence` (the replay result), `dropped_on` and `revisit_when`. A language that is listed nowhere on this page is a real gap, and gets added as planned.

## Commands by language

What each command does per language, so the token density of a map is clear: the agent reads only the fields it needs, and the fields differ by language. Sources: the extractors in `src/rco/lang`, `src/rco/registry.py`, [commands](commands.md), and a run of rco 0.2.0 at `6e590bd` on a small sample repo with one class, one function and one test per language (a check of the behavior, not a measurement of savings). `unknown` means not verified.

### What `rco map` and `rco tree` emit

Every node has `kind`, `name` and `path`; `sig`, `doc`, `attrs` and `children` appear when the language has them. `lines` is `[begin, end]`, and only the Python extractor sets it today (`line_begin` appears in `src/rco/lang/python/extract.py` and nowhere else under `src/rco/lang`); in every other language `lines` is absent. `rco map --for FILE` returns each file's nodes in `parts`, and `--list KIND`, `--search` and `--get` filter by the kinds below.

| Language | Node kinds (and `attrs.kind` of a class) | `sig` | `doc` | `lines` |
|---|---|---|---|---|
| Python | `pymodule`, `class`, `function`, `method`, `field`, `constant`; `command` and `flag` (argparse); `route` (HTTP) | with type hints | first docstring line | yes |
| JavaScript, TypeScript | `srcmodule`, `class` (class, interface, enum, type), `function`, `method`, `field`, `constant` | with types | leading comment | no |
| Go | `srcmodule`, `class` (struct, interface), `function`, `method`, `field`, `constant` | yes | leading comment | no |
| Java | `srcmodule`, `class` (class, interface, enum, record, annotation), `method` (constructors too), `field`, `constant` | yes | leading comment | no |
| C# | `srcmodule`, `class` (class, struct, interface, enum, record, delegate), `method`, `field` (fields, events, properties), `constant` | yes | leading comment, XML tags kept | no |
| Kotlin | `srcmodule`, `class` (class, interface, object, enum, annotation, typealias), `method` (top-level functions too), `field`, `constant` | yes | leading comment | no |
| PHP | `srcmodule`, `class` (class, interface, trait, enum), `method` (top-level functions too), `field`, `constant` | yes | leading comment | no |
| Ruby | `srcmodule`, `class` (class, module), `method`, `field` (attributes), `constant` | parameter names | leading comment | no |
| Rust | `srcmodule`, `class` (struct, enum, trait, mod), `function`, `method`, `field`, `constant` | yes | leading comment | no |
| Swift | `srcmodule`, `class` (struct, enum, protocol, actor, extension, typealias), `function`, `method`, `field`, `constant` | yes | leading comment | no |
| shell, PowerShell | `srcmodule`, `function` | parameters (`()` in shell) | leading comment | no |
| CSS | `srcmodule`, `field` (a rule or at-rule), `constant` (a custom property) | none | leading comment | no |
| SQL | `table`, `view`, `column`, `index`, `procedure` | column types | unknown | no |
| Docker | `srcmodule`, `class` (stage, service), `function` (CMD, ENTRYPOINT, HEALTHCHECK), `field` (COPY, ADD, RUN and more), `constant` (ARG, ENV) | yes | unknown | no |

### Which commands work for each language

| Language | `forest` | `diff` callers | `rco tests` selection | `verify` | `merge-check` uses |
|---|---|---|---|---|---|
| Python | edges; entry points (`[project.scripts]`, `__main__.py`); owns commands and routes | yes, resolved through imports, `self` and annotations | test functions (`path::test_fn`) | `--openapi` against routes, `--help-text` against argparse flags | yes (documented) |
| JavaScript, TypeScript | edges; `package.json` directories are modules | yes | whole test files | no | yes (documented) |
| Go | edges | yes, same-package files too | whole test files, with the limits below | no | yes (documented) |
| Java | edges | yes | whole test files | no | unknown |
| C# | edges | yes | whole test files | no | unknown |
| Kotlin | edges | yes | whole test files | no | unknown |
| PHP | edges | none found on the sample: a `->` call is not matched, the member separator is `.` | whole test files | no | unknown |
| Ruby | edges | yes | whole test files | no | unknown |
| Rust | edges; `Cargo.toml` directories are modules | yes | whole test files | no | yes (documented) |
| Swift | edges | yes | whole test files | no | unknown |
| shell, PowerShell | edges | yes for PowerShell; shell documented | none: no test file pattern | no | yes (documented) |
| CSS | edges | no callers | none: no test file pattern | no | unknown |
| SQL | none; owns tables and views | no callers; columns and tables added, removed or changed | a changed `.sql` file selects every test unless a code file names it | `--schema` against tables, views and columns | unknown |
| Docker | edges | no callers; `CMD` changes show | none of its own: a change selects every test when CI, the top-level Makefile or a test file uses containers, else the tests that name the file | no | unknown |

`rco baseline` works for every language that has an extractor: it estimates the tokens of the outlined `parts` of the files each commit changed, so its numbers follow the node fields above. `rco init --ci-tests` writes a pytest workflow; another test runner means editing that line.

Limits found by running the sample, each real today:

- **Go.** An import links the first non-test `.go` file of the package by name. A change to another file of that package selects nothing, and a `_test.go` file in the same package imports nothing, so it is not selected either. A test in an external package (`package x_test`) that imports it is selected.
- **PHP.** `rco diff` finds no callers for a method called with `->`.
- **Kotlin and PHP.** Top-level functions have kind `method`, not `function`.
- **SQL.** Nothing names a `.sql` file in code, so any change to one makes `rco tests` select every test.

## Repo types

| Repo type | Status | What happens | Token savings (measured) | Source |
|---|---|---|---|---|
| Single package | shipped | Modules come from the package layout | not measured as a type; see the repos below | none |
| Monorepo | shipped | Modules come from `rco.toml`, then `package.json` or `Cargo.toml`, then directories | not measured as a type | none |
| Polyglot | shipped | Each language's parser is used where there is one; other files show by path | not measured as a type | none |
| Submodules | shipped | Skipped, with a note in the output | not applicable | `tests/test_acceptance.py` |
| LFS | shipped | LFS pointer files are opaque: not fetched, not parsed as the real file | not applicable | `tests/test_acceptance.py` |
| Empty or no commits | shipped | Empty map and Tree, exit 0 | not applicable | `tests/test_acceptance.py` |
| Shallow clone | shipped | The replay command (`--last 10`) ran on shallow clones | see the repos below | C |

## Repos measured at `8730f35`

Savings are total tokens saved over the commits replayed. W/T/L is commits where rco won, tied (sent nothing, or the same size) and lost. At `8730f35` rco cost more than reading the files on 13 commits: 8 on this repo, 5 on the-mill, 0 on the 60 last-10 commits of the six outside repos. Isolated-machine pack seconds are default workers, cold / warm. Language-only replays at other shas are in the language table, not repeated here.

| Repo | Commits | Saved | Median | W/T/L | Pack seconds, cold / warm | Source |
|---|---|---|---|---|---|---|
| repo-context-optimizer (this repo) `8730f35` | 149 since 1 Nov 2026 | 62.5% | 62.3% | 121/20/8 | 1.76 / 0.81 | C |
| md2xarticle `e0eee6f` | 18 since 1 Nov 2026 | 45.2% | 33.0% | 13/5/0 | | C |
| the-mill `f6daf98` | 298 since 1 Nov 2026 | 64.8% | 61.2% | 205/88/5 | 6.41 / 0.92 (`0206ca12`) | C |
| django `c896b3e` | 10 | 57.3% | 51.0% | 10/0/0 | 13.49 / 2.96 | C |
| transformers `e5bbd1d` | 10 | 86.3% | 87.6% | 10/0/0 | 51.57 / 11.11 (`04925af0`) | C |
| vite `7d0c054` | 10 | 77.4% | 82.5% | 7/3/0 | | C |
| cli/cli `aec3808` | 10 | 83.4% | 33.1% | 10/0/0 | | C |
| ripgrep `3e85c6c` | 10 | 10.8% | 2.1% | 6/4/0 | | C |
| nvm `eb0c8b9` | 10 | 0% | 0% | 0/10/0 | | C |

The 0.1.8 package figures, including that comparison's pack seconds against aider, remain in [the 0.1.8 comparison](baseline/v0.1.8-compare.md).

## Other segments at `8730f35`

| Segment | Result | Source |
|---|---|---|
| Commits that import nothing worth outlining | A skipped map (then called a pack) is a tie. W/T/L in the repo table | C |
| Wide modules, many imported files | At the same size, aider's map covers more imported files on the-mill (3184 vs 2792 of 5353) and transformers (109 vs 45 of 234). this repo 1612 / 1597 / 1668 of 1684 (rco / aider / ctags); md2xarticle 175 / 168 / 175 of 175 | C |
| Commits that change a public signature | rco's own meter is 541/541 (this repo) and 242/242 (the-mill); that meter is not grep. Line-level grep of changed public names in importers, 26 the-mill commits: 7162 hits in 581 files, pack held 239 call-site lines, a pack line in 219/581 files. 25 commits on this repo: 5402 hits, 300 files, 483 pack lines, 210/300 files. Every pack call-site line was a grep hit | C |
| Same-token saving vs aider at rco's size, ctags, grep | Within a few points on commits where rco sends a pack. the-mill n=210: 71.1 / 71.2 / 71.5 / 73.5. this repo n=129: 63.7 / 63.7 / 67.8 / 71.0. transformers n=10: 86.3 / 86.5 / 86.3 / 88.8. Do not mix these with the all-commit totals | C |
| Pack speed | Isolated runs (fresh facts DB per worker), packs byte-identical at 1/4/8 workers. Warm is the cache. At rco `ebf039f`, 8 workers, cold / warm / warm after a small edit: the-mill 5.24 / 0.70 / 1.05, django 11.55 / 2.77 / 3.81, transformers 37.65 / 8.02 / 11.22 s; cold at 1 worker 7.71, 15.30 and 53.62 s. On replay commits (shared box, rco `8730f35`) median seconds rco / aider at rco's size / ctags: the-mill 2.90 / 1.98 / 0.01, transformers 18.6 / 43.6 / 0.14 | C |
| Losses | 13 commits, all same-folder imports after that change. Listed in the comparison | C |
| `rco diff` / `rco tree` / `rco tests` (then `affected`) / `rco verify` (then `live`) | Measured; see the comparison. tests does not show that skipping the rest of the suite is safe. verify was wrong on this repo's `--help` flags for the map command (then `pack`) | C |
| Cold-agent task success | not measured. No same-task comparison of an agent with and without rco has been run | none |

## Where the numbers come from

- **C**: [the `8730f35` comparison](baseline/main-8730f35-compare.md). Pack, compare, call-site, timing, diff, tree, affected and live figures at rco `8730f35`. Ruby at `11afa3c`, CSS at `39d574ca` vs `9dd03c7`, Swift at `14467c9`, Java / C# / Kotlin / PHP at `7cbc034`.
- **A** and **B**: [the 0.1.8 comparison](baseline/v0.1.8-compare.md), kept as the previous package. Edge-coverage counts in the language rows (ripgrep 37 of 105, vite 300 of 614, cli/cli 495 of 674) are from that run, not remeasured at `8730f35`.
- Comparison with aider's map, a ctags outline and grep: the same commits, the same 12000-token budget, tokens counted the same way for every tool. The ctags and grep baselines borrow rco's import graph and changed-name list, so they show what a cheap format can match once that work exists, not what those tools do alone.
- `none`: no measurement exists for that row.

## Still in process

- Replay and compare have not been redone on current `main` (`ebf039f`: Ruby, CSS and Swift now on `main`). Pack timing was redone there.
- Swift has not been remeasured on current `main` (`ebf039f`). The figure is still `14467c9`.
- Java, C#, Kotlin and PHP are still the `7cbc034` last-10 runs.
- SQL and PowerShell are not measured.
- No agent-task quality test has been run.

To measure your own repo, run `rco baseline`, and `rco baseline --grep` for grep plus ctags on the same commits. Its unit is only the files each commit changed, so its figures are not comparable with the replay figures above.
