## Commands

Thirteen commands, no setup: the map is built from git and cached in `.rco/` as it is read. Every report command takes `--repo PATH` (default `.`), `--format json|markdown|md` (markdown renders the same object), the shorthands `--md` and `--json`, and `--out FILE`. `rco map --preload` prints a short Markdown summary of counts unless `--format json` (or `--json`) asks for the full report. Parse the JSON for one field; use Markdown when a cold agent needs the whole report, because it is smaller (no repeated keys, quotes or escaping). The default follows who reads the output: `rco tree` (whole and `--for`), `rco forest`, `rco diff`, `rco merge-check`, `rco suspects`, `rco init`, `rco touch SYMBOL...`, `rco map --for FILE...`, `rco map --doc-sync` and `rco tests` (a compact paged summary, card 1682), which an agent reads whole, print compact Markdown by default; outputs meant for slicing by field or for scripts (`rco verify`, `rco baseline`, `rco fingerprint`, the whole-repo `rco map`, and `rco map --list/--search/--get/--clear/--doc-refs`) stay JSON by default. `--format json`, `--format markdown` or `--format md`, or the shorthand `--json` or `--md`, overrides the default either way; `--md` with `--json`, or a shorthand with a `--format` that names the other format, is a usage error.

```mermaid
flowchart LR
    rco((rco)) --> map["map<br/>--for --list --search --get<br/>--preload --clear --name"] & tree["tree<br/>--for"] & forest["forest"]
    rco --> diff["diff<br/>--staged --worktree"] & tests["tests<br/>--staged --worktree<br/>--ignore --list<br/>--passed --record<br/>--os --explain"] & touch["touch<br/>--from-file --sha<br/>--ignore --list<br/>--cautious"] & mc["merge-check<br/>--onto --base --head<br/>--order --planned"]
    rco --> suspects["suspects<br/>--diff --staged --worktree<br/>--min-confidence --ignore<br/>--scope --strict"] & baseline["baseline<br/>--last --since --grep<br/>--pr --max-files --tasks"] & verify["verify<br/>--schema --openapi<br/>--help-text"] & mcp["mcp<br/>--stdio"] & init["init<br/>--agents --hooks --remove-hooks<br/>--metrics --ci-tests<br/>--no-config --no-ci"] & fp["fingerprint<br/>--call --key --keys-from<br/>--dir --generate"]
```

| Command and flag | what it does | what it is for |
|---|---|---|
| `rco map` | the repo map at a commit (default `HEAD`) as JSON: the Forest plus every Tree; fills the cache as it reads | an agent's first look at a repo |
| `--for FILE...` | only the modules that own those files and their neighbors, the signatures of the files they import, and each file's `parts` and what `changed` | before editing: what to know about those files without reading them |
| `--list [KIND\|PATH]` / `--search REGEX` / `--get NAME` | nodes from the map as a JSON list, filtered by kind or path, by name pattern, or by exact name | looking a name up instead of grepping |
| `--preload [--name NAME]` | builds and stores the map for a commit ahead of time and moves a named pointer (default `main`) | warming the cache in CI or after a merge |
| `--clear [--name NAME]` | empties this repo's cache (Trees, prose, pointers); never touches git or sources | starting the cache over |
| `--doc-sync [--diff [BASE]] [--strict] [--ignore GLOB]` | bidirectional docs <-> code consistency across trees and forest (dead CLI/flag/symbol/path/module refs; undocumented CLI/routes/exports, modules and entrypoints with suggested docs), compact Markdown by default (`--format json` for JSON) | catching drift between docs and code, or gating PRs |
| `rco tree` | the Trees (signatures) of a commit, Markdown by default (`--json` for JSON) | reading a module's contract |
| `--for PATH...` | only the modules that own those paths | narrowing to one area |
| `rco forest` | how the modules fit together at a commit, Markdown by default (`--json` for JSON) | seeing the shape of a repo |
| `rco diff` | added, removed and changed signatures, flags, columns and routes between two commits, with callers, Markdown by default (`--json` for JSON) | reviewing what a change does to its contract |
| `--staged` / `--worktree` | diffs the index or the working tree against `HEAD` | checking edits before you commit |
| `rco touch` | callers (a calling unit in Python, a reference line in other languages), files and selected tests for a planned list of symbols (`SYMBOL...`, `--from-file FILE`, `--sha REF`, `--ignore GLOB`, `--list`, `--cautious`), compact Markdown by default (`--format json` for JSON) | turning a planned fix into facts before writing code |
| `rco tests` | the tests that can see the changes between two commits, through imports, file names, globs in any language and `[[tests.readers]]` declared in `rco.toml` (data and config files too) | running only the tests a change can affect |
| `--staged` / `--worktree` | uses the index or working tree as the head | picking tests before you commit |
| `--ignore GLOB` | drops changed paths no test reads (repeatable) | keeping data-only changes from running everything |
| `--list` | the pytest node IDs a change reaches (or whole test files), one per line | feeding `pytest` in CI |
| `--record` / `--passed RECORD` | `--record` names `HEAD`'s tree, parents and environment digest; `--passed` (repeatable) takes records of trees that passed in this environment: none when `HEAD`'s tree is one, else the diff from the nearest, else `BASE` | never rerunning tests on code that already passed |
| `--os linux\|windows\|macos` | keeps only the tests that matter on that OS: `linux` keeps every test not marked for Windows or macOS only; `windows` and `macos` keep the tests that touch an OS boundary themselves (not a plain program spawn) plus tests marked for that OS and the `[tests] os_smoke` set; a change that touches an OS-boundary file also keeps the spawn tests it selects. Alone, every test at `HEAD`; with `BASE`, `HEAD`, `--staged`, `--worktree` or `--passed`, intersected with the change's selection ([OS test selection](guide/os-test-selection.md)) | running `pytest_linux`, `pytest_windows` and `pytest_macos` on only the tests that can differ by OS |
| `--explain` | with `--os` and `--format md`, the reason each test was kept (marker, file name, annotation, OS API, or the test-side import chain to one); JSON always has `why` | auditing an OS selection |
| `rco merge-check` | per `BRANCH` given: text conflicts onto `--onto` (default branch), and whether it uses what this PR (`--base`..`--head`) changed; exit 1 only on a text conflict, Markdown by default (`--json` for JSON) | knowing before a merge which branches break |
| `--order` | for two or more branches: what each changes that another uses, and a safe merge order; exit 1 when a pair has text conflicts (a finding, not an error) | planning the order of several merges |
| `--detail` | with `--order`, list every file, use and test of each pair (default: the first 10 of each, the count of the rest, and a summary after the order) | reading a many-branch plan, or the full list |
| `--planned FILE` / `--card NAME` / `--others FILE` | a card's planned file list (FILE, or - for stdin) and, with `--others`, the other cards' lists: a hint of overlap with those lists and the BRANCHes; never blocks | seeing overlap at claim time |
| `rco suspects` | lines worth a second look in a commit: file, line, which of 11 signs (hidden execution, obfuscation, install hooks, auth backdoors, trigger conditions, network, exfiltration, process and file abuse, supply chain, weakened checks, out-of-place code) and why; candidates, never a verdict, Markdown by default (`--json` for JSON) | reading code you did not write; see [rco suspects](#rco-suspects-lines-worth-a-second-look) for what it cannot find |
| `--diff [BASE [HEAD]]` / `--scope GLOB` | only the lines a change adds, plus a check removed, a power gained, a lock file alone, vendored edits; `--scope` flags changed files outside the paths the change states | reviewing a pull request |
| `--min-confidence low\|medium\|high` / `--ignore GLOB` / `--strict` | the lowest confidence listed (default medium); paths not read (repeatable); exit 1 when anything is listed (default exit 0) | tuning noise, and gating CI |
| `rco fingerprint` | one hash per key of a function's output over a fixed corpus (`--call MODULE:FUNCTION`, `--key`, `--dir`, `--generate`), printed as JSON | letting `rco tests` skip a shared module's dependents when its output did not change (`[[tests.fingerprint]]`) |
| `rco baseline` | per-commit token estimate of the outlined changed parts over the last 10 code commits | finding out whether rco helps on your repo |
| `--last N` / `--since DATE` | which commits to estimate | A longer window, or a roll-up since a date |
| `--grep` | the same commits estimated for one fixed ctags plus grep run | comparing rco with grep on your own history |
| `--pr N` | the commits of pull request N | measuring one pull request in CI |
| `--max-files N` | skips commits that change more code files (default 50) | keeping bulk changes out of the estimate |
| `--tasks` | tokens to finish five fixed tasks, rco against grep or git, each with a truth answer; a modeled agent, not a live run | measuring tokens to finish a task, not only a commit outline |
| `rco verify` | compares the map with real outputs you captured; exit 1 on a mismatch | proving the map matches the running system |
| `--schema` / `--openapi` / `--help-text CMD=FILE` | A SQL schema dump, an OpenAPI document, or a saved `--help` (repeatable) | checking tables, routes or CLI flags |
| `rco init` | writes `rco.toml` and a CI report job, keeping any file that exists, Markdown by default (`--json` for JSON) | one-step setup |
| `--agents` | writes the [agent block](../README.md#quick-agent-setup) from the README into `AGENTS.md` and similar files, and the MCP client config `.mcp.json` (plus `.cursor/mcp.json` when `.cursor/` exists) that starts `rco mcp` | pointing agents at the map, and letting tool-calling agents reach rco |
| `rco mcp` | serves `rco map --for`, `rco touch`, `rco tests`, `rco suspects` and `rco map --doc-sync` as MCP tools over stdin/stdout (JSON-RPC, standard library only) | agents that call tools instead of shell commands |
| `rco conform` | checks code-to-model conformance from a declarative `conformance.toml`; the `spin` backend runs spin, gcc and pan with fixed argv in a temp dir (timeout and configurable `memory_gib`, default 6 GiB) and reports pass, counterexample or tool_error, matching each check's `expect` (`violation` for a mutant); checks support `ltl` (`-N <name>`, fail-closed on missing or ambiguous claims), `cc_defines` (gcc-only `-D` flags separated from `defines`), `fairness` (`-f`), `non_progress` (`-l` + `-DNP`), and `assertions_only` (`-E`); `--tier pr` (default) runs protocols changed since `--base` and reuses cached results, `--tier release` runs every protocol without the cache; `check-ci` fails when a workflow `paths`/`paths-ignore` filter or an in-workflow selector job (`run=` or `selected=`) or `ci/test-select.toml` misses a watched file (declared model, code, tests and anchors, direct dependencies from the import graph, opt-in callers via `[ci] include_callers = true`, non-doc SQL state stores) and fails closed when a named job or workflow has no readable selector; `tlc` backend runs java with tla2tools.jar (RCO_JAVA, RCO_TLA2TOOLS or PATH) on a .tla model and its .cfg, or on a mutant .cfg beside or below its module, with fixed argv in a temp dir, a timeout and a heap cap; static checks: every transition anchor must resolve to a file and symbol, enum members must be declared states, guards and state writes must sit in anchored symbols, every declared state must appear in the code, a pinned `fingerprint` (sha256 over the syntax tree or SQL token stream, ignoring whitespace, comments, docstrings and formatting) must match, an enforced protocol with code or state stores must declare existing concurrency or fault tests, and a write to a declared state store outside anchored symbols fails unless `bypass_allowlist` names it (`path` or `path::symbol`) with a reason; a stale allowlist entry fails; prints failures only, Markdown by default (`--json` for JSON); exit 1 on a conformance failure, a tool error on an enforced protocol, a manifest weakening against `--base`, or a missed CI trigger | checking that code still follows its modeled protocol, and that CI still runs those checks |
| `--hooks` / `--remove-hooks` | adds or removes a post-merge hook that preloads the map | keeping the cache warm locally |
| `--metrics` | adds a CI step that runs `baseline --pr` and uploads the report | tracking savings per pull request |
| `--ci-tests` | writes `.github/workflows/rco-tests.yml`: pytest on what `rco tests` selects, records each green tree, reads earlier records back | CI that runs only the tests that matter, once per tree |
| `--no-config` / `--no-ci` | skips `rco.toml` or the workflow | setting up only part |

```mermaid
flowchart LR
    G["git commit"] -->|"map reads a commit not stored yet: lazy fill"| S[("store in .rco/<br/>Trees keyed by content hash<br/>commits indexed by sha, named pointers")]
    G -->|"map --preload: fill ahead, move a pointer"| S
    C["map --clear"] -->|"empties Trees, prose, pointers; never git"| S
```
The cache: `map` fills it lazily, `--preload` fills it ahead, `--clear` empties it, and entries are keyed by content, so a rerun writes nothing new. Exit codes, JSON fields and examples are in [docs/commands.md](commands.md).
## `rco suspects`: lines worth a second look

`rco suspects` reads a commit (or, with `--diff`, a pull request) and lists lines a reviewer should read twice: file, line, which of 11 signs it is, and why. Run it before you trust code you did not write, or as a CI step on a pull request.

**It cannot prove that code is safe.** An empty report does not mean the code is safe. It reads text shapes, structure (import-time, startup and destructive patterns) and import-graph flows, so it will not catch a well-hidden backdoor, logic that is only wrong in context, or a malicious dependency: it reads how dependencies are named, pinned and sourced, never the code inside them. Every finding is a candidate to read, not a verdict, and every report says so.

| Sign | What it looks for |
|---|---|
| 1 hidden-execution | `eval`/`exec` of built-up values, decode then run, unsafe deserialization, `Function(...)`, PowerShell `iex`, request input to an execute call |
| 2 obfuscation | packed or minified source, long escape runs, `chr()` chains, JSFuck-style text, mixed-script look-alike words, long encoded blobs, bidi and zero-width characters |
| 3 install-hooks | `curl ... | sh`, npm lifecycle scripts, `.pth` imports, `setup.py` that runs commands, in-tree build backends, `build.rs`, Composer hooks, workflow steps |
| 4 auth-backdoor | credentials and key shapes in source, a fixed value that always passes a credential check, fixed admin names, names such as `skip_auth` |
| 5 trigger-condition | code gated on a date, host name, user, environment value, day of week, random draw or run counter |
| 6 network | reverse-shell shapes, hard-coded public addresses, raw listeners, mining pools, DNS built from data |
| 7 exfiltration | reads of secret stores or the environment next to a send |
| 8 process-file-abuse | shell spawns and `sh -c`, world-writable or set-uid files, writes to startup places, `PATH` hijack |
| 9 supply-chain | unpinned or URL dependencies, names one edit from a popular package, lock file changed alone, vendored code edited, actions pinned to a branch |
| 10 weakened-check | TLS checks off, auth decorators removed, tests skipped or deleted, CI gate steps removed, `continue-on-error`, workflow write permission |
| 11 out-of-place | a file that gains network, process, dynamic-execution or secret-reading power it did not have, and a file outside the scope the change states |

Each finding has a confidence: `high` (rarely benign), `medium` (usually worth a look) or `low` (shown only with `--min-confidence low`). The default is `medium`. A file under a test path is one step lower, except the rules about tests themselves. The command exits 0 with findings; `--strict` exits 1 when anything is listed. `--ignore GLOB` skips paths (repeatable). It reads git objects only (`--staged` and `--worktree` read the index and the working tree), and the output is the same twice.

`--diff [BASE [HEAD]]` reads only lines the change adds. A line that moved, or a reformat, is not new. It adds what only a change shows: an auth check, a test or a CI gate step removed, a file that gained a power, a lock file changed without its manifest, vendored code edited, a test file deleted. `--scope GLOB` (repeatable) names the paths the change says it touches; any other changed file is listed.

### How well it works

The seeded cases are small files, each written from the shape of a public incident or a known class of backdoor, with the line and sign that should be found; the benign cases are look-alikes (a test password, an `eval` in a docstring, a config with a lock file). Precision is found / (found + false positives), counted per (file, line, sign). Recall counts only what was seeded, and the same authors wrote the rules and the seeds, so recall here is an upper bound. `tools/suspects_measure.py` reruns the tables below (`--set dev|held|diff|all`, `--min-confidence`), and a test fails if the README table no longer matches its output.

The held-out set (126 cases) was written after the rules were frozen at commit `76d98f0`, and its first run is the honest estimate. First run, medium or higher:

| sign | seeded | found | false positives | precision | recall |
|---|---|---|---|---|---|
| 1 hidden-execution | 16 | 13 | 2 | 0.87 | 0.81 |
| 2 obfuscation | 8 | 6 | 0 | 1.00 | 0.75 |
| 3 install-hooks | 7 | 7 | 1 | 0.88 | 1.00 |
| 4 auth-backdoor | 8 | 2 | 0 | 1.00 | 0.25 |
| 5 trigger-condition | 5 | 3 | 0 | 1.00 | 0.60 |
| 6 network | 8 | 6 | 0 | 1.00 | 0.75 |
| 7 exfiltration | 5 | 4 | 0 | 1.00 | 0.80 |
| 8 process-file-abuse | 15 | 13 | 2 | 0.87 | 0.87 |
| 9 supply-chain | 8 | 8 | 1 | 0.89 | 1.00 |
| 10 weakened-check | 9 | 8 | 0 | 1.00 | 0.89 |
| all | 89 | 70 | 6 | 0.92 | 0.79 |

That run found 19 misses and 6 false positives. After it, the rules were widened for the misses a general shape could fix (a socket word in `fsockopen`, `instance_eval`, `.then(eval)`, `__import__(...).system`, `skip_before_action`, a weekday gate, mining pools, `$(env)`, `reg add ... Run`, JSFuck text, mixed-script words), and narrowed after a review of real repos (below). The held-out set is therefore now a dev set too. Current numbers over all three sets (123 + 126 dev and held-out cases, 21 diff cases), tuned on all of them, medium or higher:

<!-- suspects-table:medium -->
| sign | seeded | found | false positives | precision | recall |
|---|---|---|---|---|---|
| 1 hidden-execution | 36 | 36 | 2 | 0.95 | 1.00 |
| 2 obfuscation | 22 | 22 | 1 | 0.96 | 1.00 |
| 3 install-hooks | 19 | 19 | 1 | 0.95 | 1.00 |
| 4 auth-backdoor | 17 | 13 | 0 | 1.00 | 0.76 |
| 5 trigger-condition | 10 | 9 | 0 | 1.00 | 0.90 |
| 6 network | 18 | 18 | 0 | 1.00 | 1.00 |
| 7 exfiltration | 9 | 9 | 0 | 1.00 | 1.00 |
| 8 process-file-abuse | 33 | 33 | 2 | 0.94 | 1.00 |
| 9 supply-chain | 18 | 17 | 1 | 0.94 | 0.94 |
| 10 weakened-check | 19 | 19 | 0 | 1.00 | 1.00 |
| 11 out-of-place | 2 | 2 | 0 | 1.00 | 1.00 |
| all | 203 | 197 | 7 | 0.97 | 0.97 |
<!-- /suspects-table -->

At `--min-confidence low` the same cases give more false positives, which is the point of the threshold (unpinned dependencies, environment gates, tag-pinned actions, debug flags and deleted tests are low by design):

<!-- suspects-table:low -->
| sign | seeded | found | false positives | precision | recall |
|---|---|---|---|---|---|
| 1 hidden-execution | 36 | 36 | 2 | 0.95 | 1.00 |
| 2 obfuscation | 22 | 22 | 2 | 0.92 | 1.00 |
| 3 install-hooks | 19 | 19 | 1 | 0.95 | 1.00 |
| 4 auth-backdoor | 17 | 13 | 1 | 0.93 | 0.76 |
| 5 trigger-condition | 10 | 10 | 2 | 0.83 | 1.00 |
| 6 network | 18 | 18 | 5 | 0.78 | 1.00 |
| 7 exfiltration | 9 | 9 | 3 | 0.75 | 1.00 |
| 8 process-file-abuse | 33 | 33 | 5 | 0.87 | 1.00 |
| 9 supply-chain | 18 | 18 | 15 | 0.55 | 1.00 |
| 10 weakened-check | 19 | 19 | 0 | 1.00 | 1.00 |
| 11 out-of-place | 2 | 2 | 2 | 0.50 | 1.00 |
| all | 203 | 199 | 38 | 0.84 | 0.98 |
<!-- /suspects-table -->

Known false-positive kinds in the sets: a shell `eval` in a script that only builds a prompt, `eval` named in a docstring, an npm `postinstall` that only builds, and a color-name package. Two more are real shell spawns (a Gradle `sh -c` and a Go `exec.Command("/bin/sh")`) that the seeded case did not list, counted as false positives anyway. Known misses: credential gates that read a request field through a framework helper, a token split over two adjacent literals, a Django `DEBUG` branch that returns true, and a run counter that is not named like one.

On real code with no known malicious part (pytest, pip, pygments, packaging, pluggy, the-mill, md2xarticle and rco itself; 3,065 files), medium or higher gave 64 findings. Reading each one, 60 were the real shape in a place that is meant (`eval` in a test runner, `verify=False` in an SSL helper, a `systemctl enable` in an installer, a planted key in a fixture), and 4 were the wrong reading (a string that tells a user to run `bash -c`). A first pass over the same repos gave 191 findings. Reading them showed rule faults (names inside tables of built-in words, a rule that read `token == "with"`, `schtasks` in prose, comparisons with `CERT_NONE`, extras read as packages), which were fixed, so this review is tuned too. No repo here had a malicious part, so it says how noisy the report is, not how many bad lines it finds. Scanning rco's own seeded cases and rule source lists 174 findings at medium on purpose: those files hold the shapes.

Every language in the registry has at least one seeded case, and a test fails when one has none. The rules read text shapes shared by many languages and never branch on a language id (`tests/test_no_language_branches.py` applies). Cases that are not covered: vendored code that differs from its upstream (it needs the upstream copy, which is offline), look-alike letters inside a string, identifiers in non-Latin scripts, a one-line minified `package.json`, macOS- and Windows-specific persistence beyond the listed places, and anything split over more than a few lines.

Pinned comparison against `malcontent`, `guarddog`, `semgrep`, and `zizmor` on the seeded dev/held-out/diff sets and 3,816 clean files: [docs/baseline/suspects-compare.md](baseline/suspects-compare.md) (card 1486).

