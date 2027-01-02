# Changelog

## 0.5.0 - 2027-01-01

### added

- add conform wave 3 trace replay, spec table, contracts, advisory, and README cleanup
- add code mapping, bypass scan and the tlc backend to conform
- add the spin backend and conform check-ci
- protocol selector coverage and conform foundation
- add default-on local JSONL telemetry for CLI invocations

### security & provenance

- **rco security scan:** version `0.4.8`; outcome `not recorded` (findings: not recorded)
- **scan classifiers:** none
- **hc / hc-runtime:** version `hc 0.2.4`; verification `not recorded`
- **shipped classifier bundles:** `rco_concepts` (id=`v0001`, manifest_sha256=`9c73ccd270b73bc10ba67512770f1d9b6671c0bcba5d9378c8c460128732bd96`, mode=`not recorded`); `rco_concepts` (id=`v0002`, manifest_sha256=`f2495b8f3c991034e62cf5393b51e42bfd80f9a66447fd50b414304f192fc2df`, mode=`not recorded`); `rco_suspects` (id=`v0004`, manifest_sha256=`5411d6fc9c8095c7884814ca15e371ea7abc61614c1949404809d907caddff71`, mode=`not recorded`)

## 0.4.13 - 2027-01-01

### added

- token ceiling, hash-seed determinism test, and 0.4.12 doc nits

### changed

- bump si4ai/.github pin to 273486fb

### security & provenance

- **rco security scan:** version `0.4.8`; outcome `not recorded` (findings: not recorded)
- **scan classifiers:** none
- **hc / hc-runtime:** version `hc 0.2.4`; verification `not recorded`
- **shipped classifier bundles:** `rco_concepts` (id=`v0001`, manifest_sha256=`9c73ccd270b73bc10ba67512770f1d9b6671c0bcba5d9378c8c460128732bd96`, mode=`not recorded`); `rco_concepts` (id=`v0002`, manifest_sha256=`f2495b8f3c991034e62cf5393b51e42bfd80f9a66447fd50b414304f192fc2df`, mode=`not recorded`); `rco_suspects` (id=`v0004`, manifest_sha256=`5411d6fc9c8095c7884814ca15e371ea7abc61614c1949404809d907caddff71`, mode=`not recorded`)

## 0.4.12 - 2027-01-01

### added

- shadow: default shadow mode ON for rco_suspects and rco_concepts + agent-first README
- suspects: cross-language unsafe deserialization detection (#540)

### security & provenance

- **rco security scan:** version `0.4.8`; outcome `not recorded` (findings: not recorded)
- **scan classifiers:** none
- **hc / hc-runtime:** version `hc 0.2.4`; verification `not recorded`
- **shipped classifier bundles:** `rco_concepts` (id=`v0001`, manifest_sha256=`9c73ccd270b73bc10ba67512770f1d9b6671c0bcba5d9378c8c460128732bd96`, mode=`not recorded`); `rco_concepts` (id=`v0002`, manifest_sha256=`f2495b8f3c991034e62cf5393b51e42bfd80f9a66447fd50b414304f192fc2df`, mode=`not recorded`); `rco_suspects` (id=`v0004`, manifest_sha256=`5411d6fc9c8095c7884814ca15e371ea7abc61614c1949404809d907caddff71`, mode=`not recorded`)

## 0.4.11 - 2026-12-31

### changed

- `rco map --for` shadow mode uses the bundled rco_concepts cycle 10 CPU blend (v0002) (#536).

## 0.4.10 - 2026-12-27

### changed

- `rco tests` prints a compact paged markdown summary by default; `--json` keeps the full selection (#528).
- rco_concepts shadow mode now uses the bundled bge-base v0001 model, and `rco map --for` can log shadow predictions with `--classifier-mode shadow` and `--shadow-log FILE` (#527).
- The bundled rco_suspects shadow model is v0004, and the README documents the classifiers (#526).
- `rco_concepts` gains a fail-open shadow mode (#525).

## 0.4.9 - 2026-12-26

### changed

- Agent-read commands print compact Markdown by default, with `--md` and `--json` shorthands. Commands meant for slicing or scripts stay JSON by default (#517).
- `rco_concepts` reports the hybrid-classifier 0.2.0 profile decision for the requested profile (#516).
- `rco suspects --classifier-mode shadow` scores the bundled rco_suspects v0001 classifier beside the rule-based scan. The rule-based report stays the decision (#519).
- Shared `pytest_os` gate is wired, and macOS pytest stays out of that blocking gate (#515, #518).

### fixed

- Docs describe the Markdown defaults instead of saying JSON is the default for every command, and the bundled suspects model manifest names v0001 (#520).

## 0.4.8 - 2026-12-25

### changed

- Wave 1: `--help` for `rco` and each of the thirteen commands describes when to use it, with copy-pasteable examples, defaults, the output format, and errors. A usage error keeps its first stderr line and exit code 2, then prints one `rco.error/1` JSON line with the valid options, a suggestion, a concrete example fix, and a help pointer (#508).

### fixed

- Help examples run when copied, `--format` accepts any case, and `rco.error/1` examples are repaired from the caller's own arguments. README and `docs/commands.md` no longer say every command prints JSON by default (#509).
- The `rco tset` help pointer names `rco tests --help`. A bad `rco fingerprint --call` is a usage error, and its JSON example is the working call. Help and error examples that name `origin/main` use `HEAD~1` when that ref is missing (#510).
- Every `rco fingerprint` usage error puts the working call in the JSON example. Guide examples store a default-base placeholder and fill in `origin/main`, or `HEAD~1` when that ref is missing (#511).

## 0.4.7 - 2026-12-25

### changed

- Wave 2: `map` and `map --doc-sync` language parity for namespace-qualified refs, re-export aliases, and doc comments in `.pyi`, Protocol Buffers, GraphQL, and Vue/Svelte/Astro `<script>` blocks (#500).
- Wave 1: test-function selection and callers parity. Java moves onto the shared `fn_nodes` rule, bats `@test` and `test_*` spans, Vue/Svelte/Astro script-function narrowing, and names inside Ruby and Swift interpolations (#501).
- Wave 3: SQL is a registry language, and generated Protocol Buffers and GraphQL stubs link the schema they come from (#502).
- Wave 4: string-literal edges, tsconfig workspace package `extends` and `include`/`exclude` scoping, `go.work` module-to-module `replace`, per-method OS markers, pester and bats `load` edges, CLI and HTTP extractors, `map --imports` externals parity, and a `docs/languages.md` capability-matrix guard (#503).

### fixed

- `touch` resolves `path:Class::method` and Ruby `Class#method`, indexes SQL schema objects and COBOL paragraphs, and gives Terraform variables and outputs kind-qualified aliases. `suspects` lists Go `plugin.Open` and Rust `libloading` dynamic loads. `map --doc-sync` no longer reports barrel export-list nodes, and `--diff` accepts more declaration modifiers (#499).
- `map --doc-sync` ignores namespaces declared only in tests or fixtures, so framework prose such as `app.route` is not reported dead. `docs/languages.md` no longer names the deleted `java_nodes.py` (#504).

## 0.4.6 - 2026-12-25

### changed

- Wave 2 splits large modules into package folders, and callers keep working through the package re-exports, with no behavior change: `src/rco/ci/suspect_rules.py` (#478), `src/rco/ci/touch.py` (#479), `src/rco/prose/derive.py` (#480), `src/rco/lang/rust/cli.py` (#481), `src/rco/lang/rust/edges.py` (#482), `src/rco/ci/suspect_slice.py` (#483), `src/rco/ci/suspects/scanner.py` (#484), `src/rco/measure/tasks.py` (#485) and `src/rco/registry.py` (#486).
- Current docs name the Wave 2 package folders: `docs/languages.md`, `docs/architecture.md`, `docs/support-matrix.md`, `docs/design/tree-contract.md`, `docs/design/forest-contract.md`, `docs/design/reader.md`, `docs/guide/test-environments.md` and `docs/commands.md` (#487).

### fixed

- `rco map --for` links every non-test `.go` file in an imported Go package directory, not only the first alphabetical file, and `rco touch` matches a `Class.method` query written with `::` when the query does not name a file or module path (#492).
- `rco map --for` follows barrel re-exports in TS/JS, Python and Rust, up to 2 hops, so the defining file is no longer hidden behind the barrel (#493).
- `rco map --doc-sync` catches bare renamed backtick symbols and Go/Rust package or module qualified dead refs, and in diff mode checks declarations removed by the diff (#494).
- `rco tests` and `rco touch` propagate transitive caller taint and narrow non-Python test functions across JS/TS, Go, Rust, Java, C#, Kotlin, PHP, Ruby, Swift and C/C++ (#495).
- `rco map --doc-sync --diff` ignores removed docstrings, comments and string lines when it looks for removed declarations, so a removed docstring no longer reports a false dead symbol (#496).

## 0.4.5 - 2026-12-24

### changed

- CI runs the spin models (`verify/spin/run.sh`) and the code-to-protocol tests under `ci_gate` when a change touches the protocol paths (`verify/spin/**`, the publish-protocol code, its property tests, the spin gate, or `ci.yml`); `protocol_select` always runs, and a skipped `protocol_conformance` is green only when no protocol path changed (#475).
- `docs/languages.md` describes the library-only `rco.concepts` package behind the optional `repo-context-optimizer[concepts]` extra, and the README install section adds `pip install "repo-context-optimizer[concepts]"` (#475).

## 0.4.4 - 2026-12-24

### added

- Optional `rco[concepts]` extra integrates hybrid-classifier (`hybrid-classifier>=0.1.1`) for concept scoring; core dependencies stay empty (#472).

### changed

- `src/rco/ci/affected.py`, `src/rco/core/pack.py` and `src/rco/lang/sql/extract.py` are split into package folders; callers keep working through the package re-exports, with no behavior change (#471).

## 0.4.3 - 2026-12-24

### changed

- `rco map --search` applies the resolved `[filters]` threshold to a match-quality score per hit (exact name 1.00, whole-name match 0.90, name prefix 0.80, name match elsewhere 0.55, module-only match 0.40): the recall default 0.30 keeps every hit, balanced 0.50 drops module-only hits, and precision 0.70 also drops names matched mid-word. Filtering also applies with `--docs`/`--doc-text`; `--list` and `--get` are unchanged (#468).
- `tools/concept_ab.py score-hybrid` applies per-class overrides (`--class-threshold`, `[concepts.thresholds]`) per concept during scoring (#468).

### fixed

- `src/rco/core/model_warm.py`: per-key locks are reference counted and removed only when no caller holds or waits on them, so LRU eviction, `evict` and `clear` can no longer double-load a key (#468).
- `tools/concept_ab.py`: bad filter values, and a `--repo` that is not a git repository, print a usage error and exit 2 instead of a traceback (#468).
- The off-macOS c case in the env tests skips when `c++` is not installed (#468).

## 0.4.2 - 2026-12-24

### added

- Tunable filter config in `rco.toml` and on the CLI (`rco.core.filters`): `[filters]` and `[concepts]` sections, with `recall` (default, threshold 0.30), `balanced` (0.50) and `precision` (0.70) presets, per-class threshold overrides, and CLI override order `--class-threshold` > `--threshold` > `--filter-preset` > `rco.toml` > `recall` (#465).
- Warm model preloading (`rco.core.model_warm`): concurrent callers load each model once, distinct models warm in parallel, and a bounded LRU evicts old entries; wired into `tools/concept_ab.py` (#465).

### changed

- `src/rco/core/docsync.py` and `src/rco/lang/python/cli.py` are split into package folders; callers keep working through the package re-exports, with no behavior change (#464).

### fixed

- The validator R18 claim and license probe check Apache-2.0 instead of MIT (#462).

## 0.4.0 - 2026-12-23

### changed

- License changed from MIT to Apache-2.0 as of 0.4.0 to provide an explicit patent grant for smoother enterprise adoption. Earlier releases remain under the MIT License.

## 0.3.10 - 2026-12-22

### added

- `rco map --imports` prints the normalized external imports (packages, crates, namespaces) of each code file, as JSON by default and as compact Markdown with `--for`, for every language that imports a package (Python, JS/TS, Vue/Svelte/Astro, Go, Rust, Java, Kotlin, C#, Swift, PHP, Ruby, C/C++). The names are kept in the facts store by blob id, and the default map does not grow (card 1623, #453).

### changed

- Sig and doc parity across the language backends (card 1622, #451): a C# doc line reads an XML doc comment as its summary text; a C or C++ source file shows the functions, types and members it defines, with sig and doc; Vue, Svelte and Astro component nodes carry the file's leading comment as their doc and props carry the comment above them; a shell function sig lists the positional parameters its body reads; a Ruby `attr_*` field has that macro as its sig; the comment above a Protocol Buffers or Dockerfile node is its doc; GraphQL descriptions are doc lines, and a `#import` line is no longer the file doc.
- `attrs.decorators` now covers JS/TS, Java, Kotlin, C#, Swift and PHP, dropping compiler-hint noise (card 1623, #453).
- `rco tests --os windows|macos` treats a plain program spawn as a weak spawn signal instead of an OS-sensitive one; such a test is kept by the `[tests] os_smoke` set in rco.toml, or when the change touches an OS-boundary file. A shell spawn stays OS-sensitive, and a test that imports another test file is no longer tainted by it (card 1625, #452).
- `rco tests`: a changed data or config file no longer runs every test when something reads it. Readers are a code file with a glob literal the file matches (any language but Python, a bare glob in shell too), a Python walk or glob with a file-kind pattern, or a `[[tests.readers]]` rule in rco.toml (`tests = []` for files only a CI job reads). A manifest change that touches only metadata keys (pyproject.toml, Cargo.toml, package.json, composer.json) counts as a data file. A file with no reader keeps the full-suite fallback (card 1626, #454).

## 0.3.9 - 2026-12-22

### changed

- `rco touch` lists callers of a symbol defined in TS/JS, Go, Rust, shell or another non-Python language as reference lines (`file:line`, JSON field `line`) instead of reporting none; the Python caller output is unchanged.
- `rco map --for`, `rco tests` and the Forest follow Python uses that appear only as string literals (card 1383): `import_module("pkg.mod")`, `importlib.import_module(...)`, `__import__(...)`, a whole-string dotted module name in a module-level table, and a `"pkg.mod:attr"` entry-point string. Literal only; an f-string, a concatenation, a variable or `getattr` adds no edge. The Python extractor version moves to 5, so stored edges are rebuilt.
- `rco map --for`, `rco tests` and the Forest follow names spelled out as string literals in more languages, with the same literal-only rule as Python: `Class.forName("a.b.C")` (Java, Kotlin); `Type.GetType("N.T[, Assembly]")` and `Assembly.Load("Name")` (C#); `const_get("Mod::Name")`, `"Mod::Name".constantize` and `.safe_constantize` (Ruby); a whole string that names an in-repo class, `'App\Foo\Bar'` (PHP); `jest.mock`, `vi.mock` and `import.meta.glob` with a literal (JavaScript, TypeScript); `include!("x.rs")` (Rust); and a script run by path, `bash x.sh` or `./scripts/x.sh` (shell). An interpolated, concatenated or variable name adds no edge. The Java, Kotlin, C#, Ruby, PHP, JavaScript, Rust and shell extractor versions move up one, so stored edges are rebuilt.
- `rco tests --os` knows more systems and languages: C# has its own OS-sensitive list (`OperatingSystem.Is*`, `RuntimeInformation.IsOSPlatform`, `Process.Start`, `[SkipOnPlatform]`, `[PlatformSpecific]`), and a class-level or top-level marker now limits a file to the systems it names in C#, Java and Kotlin (`@EnabledOnOs`, `@DisabledOnOs`), JavaScript and TypeScript (`describe.runIf`, `describe.skipIf` on `process.platform`), Ruby (`skip if Gem.win_platform?`, a `RUBY_PLATFORM` guard), PHP (`#[RequiresOperatingSystemFamily]`, `@requires OS`, a `setUp` skip) and shell (`uname`, `$OSTYPE`, `$IsWindows` guards that exit). A marker on one method only makes the file OS-sensitive.
- Shell test files are recognized: `*.bats`, `test_*.sh` and `*_test.sh` (the shell extractor now claims `.bats`, so its version moves up one).
- `rco suspects` lists a load by a built value in JavaScript (`require(name)`, `import(name)`), PHP (`include $name`, `require $name`) and Ruby (`const_get(name)`, `name.constantize`), and Ruby `eval` of a built value, beside the Python, Java and C# forms it already read.
- `rco tests` narrows a test file to its test functions in Kotlin, C#, Swift, PHP, Ruby, and C and C++ (`path::name`), as it did for Python, Go, JavaScript, TypeScript, Rust and Java: a test is picked when its body names a changed function, or the change spreads to it through the functions of the files that import the change, or it changed itself. A test file runs whole, with a reason, when no test names the change, a fixture hook changed, or code outside its functions changed. The rule is one shared module (`rco.ci.fn_nodes`) over a `test_fns` entry each language gives the registry; contract rows for these languages now list `test_functions` as emitted.
- JavaScript and TypeScript imports follow `tsconfig`/`jsconfig` `paths` and `baseUrl` (with `extends` and solution-style `references`), the `exports` map of a workspace package, and `package.json` `imports` (`#name`). Go imports prefer the directory a `go.work` `use` line or a local `replace` line names when two `go.mod` files declare a module path, and a local `replace` binds its module path to its directory. The JavaScript and Go extractor versions move up by one so stored edges are rebuilt.
- `rco map --docs`, `--doc-refs` and `--doc-sync` read doc comments as well as Python docstrings: the names in backticks inside `///` and `/** */` blocks (C, C#, Java, JavaScript, Kotlin, PHP, Rust, Swift), Go `//` runs and Ruby and shell `#` runs link to the node they name (new `Language.doc_comments` rule, `rco/lang/doccomments.py`). The dead qualified-symbol check of `--doc-sync` also reads `Class::member` and `Class#member`. A comment that names a node of its own file is not a link, even where the language gives no `lines`.
- `rco map` shows commands, flags and routes for C#, PHP, Ruby and Swift, and routes for Go: CommandLineParser and System.CommandLine, Symfony Console and Laravel Artisan, Thor, swift-argument-parser; ASP.NET controllers and minimal APIs, Laravel and Symfony routes, Rails routes files and Sinatra, Vapor, and net/http, gin, echo, chi and gorilla/mux. The Forest owns those commands and routes. The new extractors are `csharpcli`, `csharphttp`, `phpcli`, `phphttp`, `rubycli`, `rubyhttp`, `swiftcli`, `swifthttp` and `gohttp` (version 1); the stored map facts of every language are rebuilt once.
- A parity test (`tests/test_registry_hook_parity.py`) fails when a registered language neither implements an optional `Language` hook nor is listed with a reason, so a new technique cannot ship for one language only. It covers the test-function, doc-comment, command and route hooks.
- The `rco.core.refs` docstring now says non-Python caller matching runs for every registry language.
- Docs and comments no longer say the macOS job runs on release folds and tags, and the `rco touch` docs use language-neutral symbol names.

## 0.3.8 - 2026-12-22

### changed

- CI: `pytest_windows` and `pytest_macos` run only the tests `rco tests --os windows` and `rco tests --os macos` keep, through `ci/run_selected_tests.py --os`, instead of the full suite; an empty selection runs no tests (card 1618, #438).
- Generalized `rco fingerprint --py-strings` to `--source-strings` (keeping `--py-strings` as a deprecated alias), removed Python-centric phrasing from `rco tests` and `rco touch` help text, extended `rco touch` symbol resolution across non-Python languages (TS/JS, Go, Rust, and other registry extractors), and fixed `rco tests --os` on single-branch/detached-HEAD checkouts (card 1423, #437).
- CI: `pytest_macos` is dropped from the gate plan until it can run reliably on hosted macOS runners (the job stays in `ci.yml`, unplanned); Windows still runs on a release fold into `main` and on a `v*` tag (#441).

## 0.3.7 - 2026-12-22

### added

- Concept classifier tools: stdlib code-shape feature extractor (`tools/concept_shape.py`, card 1483) and frozen-eval S6 soft-gated hybrid, S8 precision OR-union, and repo-bootstrap CI (`tools/concept_ab.py score-hybrid`, card 1482), plus the frozen `bge-small` + S6 benchmark record in `docs/baseline/concepts.md` (#434).
- Docs: pinned scanner comparison of `rco suspects` against `malcontent`, `guarddog`, `semgrep`, and `zizmor` (`docs/baseline/suspects-compare.md`, card 1486, #433).

- `rco tests --os linux|windows|macos` selects, for one OS, only the tests that matter there, with `--explain` giving each test's reason; it composes with diff selection (card 1618, #430).

### changed

- adopting guide: lists all thirteen commands (`mcp` included), the generated workflow's `checks: write` permission and the default output formats, and records a cold adoption pass on md2xarticle (card 1230, #431).
- docs: `docs/measure/docsync-vs-grep.md` records the scenario 7 status (cold runs not made yet) and the share of doc sections and contracts with no exact doc link, per language (card 1499, #432).
- CI: `pytest_windows` and `pytest_macos` run on a release fold into `main` and on a `v*` tag, not on every merge into `main`. Dependabot groups pip updates into one pull request (#429).

## 0.3.6 - 2026-12-21

### changed

- Removed unused imports and unused local assignments left after the earlier cleanup (#424).

- Split five oversized modules in `src/rco/` (`nodes`, `suspects`, `doclinks`, `init`, `metrics`) into package folders with re-exports in each `__init__.py` (#425).

- Cold `rco tests` builds the code-text name runs of a Python file only for candidate reader files, from their own cached view, instead of for every Python file (#426, card 1480).

## 0.3.5 - 2026-12-21

### added

- `rco mcp` runs rco as a stdio MCP server, and `rco init --agents` writes the MCP client config for coding agents (card 1610, #416).

- `rco map --doc-sync` checks docs and code both ways across tree and forest: it reports doc references with no code behind them and code with no doc (card 1611, #417).

- `rco map --doc-sync --diff [BASE]` with `--strict` checks only newly added dead refs in touched doc lines and newly broken untouched docs from deleted code, and exits 1 on findings. The check also validates qualified symbols and CLI flags, every undocumented code item names a `suggested_doc`, and `rco mcp` gains the `rco_doc_sync` tool (card 1611, #419).

### fixed

- The suspects slice finds JS arrow functions such as `const beta = () => {...}` and JS class methods as symbols; those loops sat after a `return -1` and never ran (#420).

### changed

- Removed unused functions, constants, imports and test code found by the read-only audit (#420).

- The adopting-rco guide lists all twelve commands, including `rco touch` (#418). Design docs, `verify/spin/README.md` and `docs/README.md` point at current paths and link the baseline notes (#420).

## 0.3.4 - 2026-12-20

### added

- `rco touch SYMBOL...` prints callers, touched files and selected tests for a planned list of symbols before any diff exists, using the same import-graph and test-picking logic as `rco tests` (card 1585, #410). Names that match nothing or more than one definition are reported rather than guessed. It prints compact Markdown by default.

### changed

- Source reads adapt to the batch: large cold batches of git blobs are read across worker threads, and pure view builds are parallelized when miss batches pass a threshold, while cache reads and writes stay on the caller thread and blob reads are not duplicated (card 1600, #411).

- CI runs the hidden-code diff scan on `pull_request` only, so merge-queue, push-to-main and tag runs no longer start a runner for it (#408).

- CI runs the shared hygiene scanner once per event, strict and with the rco reports; the separate report-only `hygiene_report` job is gone, and the check name `hygiene / hygiene_report` stays (#409, #412).

## 0.3.3 - 2026-12-20

### added

- `rco suspects --slice-mode files|symbols` trims each suspect slice to the enclosing symbol or hunk instead of the whole file, and every finding line is kept (card 1498, #401). On this repo at `release/0.3.2`, the symbol slice is 25,830 bytes against 54,504 for the file slice; on the-mill `main`, 16,577 against 130,204.

### changed

- `rco suspects` cold scans are faster with byte-identical output (W1, #405): the per-rule literal scans became one cached scan per file, the cross-file graph is skipped when no file can raise it, and the homoglyph, escape-run and text checks scan fewer candidates. Cold runs measured 1.3x to 2.4x faster on rco, ripgrep, the-mill and redis.

- `tools/check_hidden_code.py` is replaced by `rco suspects --diff`; its unmapped-exec and test-select map checks moved to `ci/test_select.py --map-report` (#402).

- `rco map --for FILE...` prints compact Markdown by default, because an agent reads it whole before editing those files; `--format json` gives the JSON. The whole-repo `rco map` and `rco map --list/--search/--get`, which callers slice by field, stay JSON by default. `--format json`, `--format markdown` or `--format md` overrides the default either way.

- `rco map --for` outlines only the symbols the `--for` files name in the files they import (an imported file none of whose symbols is named keeps its whole outline), and its Forest holds the owning modules and the modules of the imported files, not every one-hop module of the owner. On this repo, `rco map --for src/rco/ci/plan.py` goes from 68,019 bytes (20,496 tokens) of JSON and 35,003 bytes (10,023 tokens) of Markdown to 28,931 bytes (8,681 tokens) of JSON and 13,821 bytes (3,916 tokens) of Markdown; vite's `packages/vite/src/node/server/hmr.ts` goes from 115,312 bytes of JSON and 72,372 bytes of Markdown to 55,885 and 31,559 bytes.

## 0.3.2 - 2026-12-20

### changed

- `rco suspects` adds rules for agent instruction files (card 1498, #393): download piped to a shell, a base64 payload decoded and run, a directive to send keys or the environment out, ignore-previous-instructions directives, an HTML comment hiding a command, and zero-width or bidirectional characters.

- `rco suspects` cleans benign false positives in shell-spawn and download-then-chmod (card 1498, #394).

- `rco suspects` fixes the cold suspects slowdown (card 1602, W1) and the ripgrep reread on a one-file edit (card 1603, W2), and fixes two stale doc lines (#395).

- `rco suspects` reads the agent-injection rules on all text and doc files (card 1498, #396).

- `rco suspects` cuts benign slice bloat from env copies, distant home lookups and masked secret request prose (card 1604, W3, #397).

## 0.3.1 - 2026-12-19

### changed

- `rco suspects` declares, for every rule and check, the coverage-matrix row it serves and the level that reads it (text, structure or behavior), from the coverage table in `rco.ci.suspect_rules` (card 1498, layer 1). A test reads `docs/design/suspects-coverage.md` and fails a rule on an unknown row.

- `rco suspects` adds text-level rules (card 1498, layer 1): high-entropy tokens, short string pieces joined into a call, URL or command, rot13 text, typosquat names by edit distance to well-known packages, and crypto-miner signs.

- `rco suspects` adds structure-level checks (card 1498, layer 2): destructive disk and delete logic and fork bombs, import-time payloads, startup files (`sitecustomize`, `usercustomize`, `.pth`) that execute, spawn or reach the network, and shipped binaries the scanner cannot read as text.

- `rco suspects` adds behavior-level checks (card 1498, layer 3) on the import graph: a source reaching a sink, a file or import chain that pairs capture, secrets, downloads, compute or persistence with network or execution, and an entry module that imports import-time code.

- The `rco suspects` high-entropy check now needs a token of 64 or more characters (was 32) and skips certificate and public-key files and PEM blocks (card 1498). On the suspects eval at 3821ef5 it flags 293 of 417 malicious samples, the same as the baseline, and benign high-entropy hits fall from 3,329 to 76.

### docs

- 0.3.0 fold cleanups (#386): the README work-in-progress label says 0.3.0, `docs/design/reader.md` says the reader layer shipped in 0.3.0, and the reader batch test points at `src/rco`.

## 0.3.0 - 2026-12-18

### changed

- One reader layer for file content (card 1594). File content and cached facts are read through `rco.core.reader.BaseReader` and its readers, over `rco.core.sources.Sources`, and the legacy per-blob helpers are removed. An AST guard test (`tests/test_reader_guard.py`) fails on a blob read outside that layer. CLI outputs stay byte-identical to 0.2.5.

- The remaining per-file cache loops are batched (cards 1599 and 1601). `rco diff --stale-docs` keeps one facts scope, and doc mentions, doc sections, records and the CI affected and node lookups ask the reader once for every file instead of once per file.

- `rco.ci.suspect_archive` reads package archives in memory (card 1498, step 1), with a coverage matrix doc.

### fixed

- `rco tests --list` on Django (task S4-dj) selects the direct set by default and includes `template_tests.filter_tests.test_slugify` without `--cautious` (card 1546). It recognizes test classes on bases such as Django's `SimpleTestCase`, follows aliased imports, and stops a directory walk in a method from spreading a shared method name.

### docs

- `docs/architecture.md`, `docs/proof.md`, `README.md` and `docs/guide/test-selection.md` describe the reader layer and the card 1546 test-selection fixes.

## 0.2.5 - 2026-12-11

### fixed

- Each rco run reads each git blob at most once (card 1574). The whole command is one per-run memo scope, so no module can read a blob again: on RCO itself, `merge-check` read 2,695 blobs for 739 distinct, `forest` 1,596 for 974, `map --doc-refs` 1,544 for 974, `diff` 750 for 636 and a cold `map --preload` 2,658 for 974; each now reads each distinct blob once. With a warm facts store, `rco map --preload` reads no blob (was 619) and `rco tree` reads no blob (was 977): the module layout is kept by blob id (next entry). The code text that import edges, entry points, doc links and checks come from is kept by blob id in the next entry (card 1582).

- A warm facts store means no blob is read from git for facts the store holds (card 1582). The facts that were keyed by a hash of file text, so the text had to be read to look them up, are now kept by blob id, path, extractor versions and (where the rule is in rco itself) a hash of the code that made them: import edges and the repo facts digest, entry points, the module layout, doc mentions and sections, flag mentions, call sites, caller references, the call index, test readers and directory scans, selected test nodes, CI text, token counts of the `--for` files and the suspects scan of each file. File text is read through `rco.core.sources.Sources`, which reads a blob only when a rule asks for its bytes. On RCO at d9f648f a second run reads 0 blobs for `map`, `map --for`, `forest`, `tree`, `diff`, `tests`, `merge-check` (with and without `--order`), `suspects`, `map --doc-refs` and `baseline`; it read 620, 620, 620, 3, 619, 625, 668, 673, 974, 692 and 646 before. On RCO at 8e7d78c a cold `diff` reads 519 distinct blobs instead of 636 and a cold `merge-check` 581 instead of 697. After a commit that changes one file, `tree`, `diff`, `merge-check` and `suspects` read only that file; `map`, `forest`, `map --for`, `tests`, `merge-check --order` and `baseline` still read files they do not need (see the next entry and the open cards).

- `rco map --doc-refs` is fast again on a cold run (card 1582): flag mentions are found with one pass per file instead of one regex per flag per line, and doc mentions are read in one git call. On RCO at 8e7d78c a cold run took 7.3 s before and 3.2 s after (0.2.4: 2.9 s).

### changed

- `rco tests` selects fewer tests for a small change (card 1518): three name leaks that fanned a change out to most tests are closed. On the-mill #619 (ee31869..f8cb664) the default selection is 467 test files, a subset of the 539 that 0.2.4 selected; `--cautious` selects 580, a superset of the old 539.

- `rco map --doc-refs` lists where each flag is mentioned (card 1544): a new `flag_mentions` key gives, for each flag contract, the doc, man page and completion-file lines outside its definition that name it, and a Rust CLI that declares flags through its own trait (ripgrep's `name_long()`) now yields flag contracts. On ripgrep 3e85c6c, `--max-columns-preview` lists CHANGELOG.md:881, GUIDE.md:569 and crates/core/flags/complete/rg.zsh:200-202.

## 0.2.4 - 2026-12-10

### changed

- The package description (the PyPI one-liner) is now "Gives coding agents a token-dense map of any repo: signatures, what a change touches, and which tests to run. No model or keys needed." The README opens with the same sentence, and its install block says Python 3.12 or newer.

### added

- README: a short Examples section after the 30-second start, with five tasks (before editing a file, looking up a name, reviewing a change, testing a change, planning merges), each with the command, a trimmed excerpt of its real output and the measured comparison from the same run. The README is also reordered top-down: install, languages, the agent block, Examples, output format (JSON by default, Markdown for the whole context), then the command tables and the other sections; content is moved, not dropped. Final order: the one-liner, install (Python 3.12 or newer), languages, Examples, output format, Using rco with an agent, CI savings, 30-second start, the command tables with the moved test-environment paragraph, then Work in progress, the remeasure and the proof.

### fixed

- The agent remeasure kit is kit version 3 (card 1534): the S4-cli key also accepts the two `pkg/cmd/skills/publish` tests that fail on topic only when the panicking `TestPublishRun/duplicate_tag_errors` subtest is skipped, and the prompt frame asks for a fenced json block whose top-level object is the answer itself.

- `rco map --preload` on a cold checkout printed the whole `rco.update/1` JSON, listing every extracted and queued module (168,719 bytes on django at c896b3e). By default it now prints a short Markdown summary with counts; `--format json` still prints the full `rco.update/1` report, unchanged.

- The agent block that `rco init --agents` writes now says when to use each user-facing command (`map`, `tree`, `forest`, `diff`, `tests`, `merge-check`, `map --doc-refs`, `suspects`), and asks for the measured line in the PR body only when the task opens or updates a PR, never a line that counts 0 files (card 1521). The remeasure kit's version table is kit version 2: tw and mill 0.8.21, rco 0.2.4, and the new block.

- Outside text no longer crashes rco with an encoding error (PR 318). File names, file bodies, commit messages, author names, and Python string literals such as `"\udcff"` are decoded, displayed, written and stored through one boundary, `rco.core.textio`. A lone surrogate is shown as the ASCII escape `\udcxx`, and JSON uses the JSON escape only when a surrogate is present, so output for valid text is unchanged.

- `rco merge-check --order` is about 3x faster on a C repo and 2.2x on a Python one, with the same output (card 1557). The plan ran outside the per-run memo and facts scope, so every branch and pair read the same blobs again: 27,870 blob reads for 1,956 distinct blobs on redis, and 105,633 for 6,311 on transformers. Each blob and tree is now read once per run, the facts store is opened once, and three per-path costs (language lookup, file-name scans, tree scans) are kept for the run. On redis (4 branches, warm cache) it takes about 3.0 s instead of 9.2 s; on transformers about 21 s instead of 46 s. Not changed: a warm run still reads every code blob from git once, to build import edges.


## 0.2.3 - 2026-12-05

### added

- Doc-to-contract links (card 1488), off by default; with no flag the output is byte for byte
  the same as 0.2.2. `rco map --docs` adds `docs` pointers (`path:start-end`, from the git work-tree
  root) to each node that a README, a Markdown file under `docs/` or a docstring names by exact name.
  `--doc-text` prints the linked spans as Markdown for a cold agent. `rco diff --stale-docs` lists the
  doc spans that name a changed or removed contract and that the diff did not touch. `rco map --doc-refs`
  reports dead references, undocumented commands and flags, and link coverage per language. Known limit:
  most public contracts have no exact-name link, and the stale-doc check misses many doc edits, so use
  it as a hint, not a proof. Link precision and the cold-agent check are still to be measured by someone
  who did not build the feature.
- The output-format habit (`--format json` for one fact, `--format markdown` for a cold pass) is in the
  agent docs.

### fixed

- `rco tests` cold on a large Python suite is back near 0.2.1 (card 1480). On django
  (`c896b3e536e5`, `rco tests HEAD~3 HEAD`) the median cold time is 20.5 s, against 88.0 s on the
  0.2.2 tip and 23.6 s on 0.2.1, with the same 261 of 641 test files and 1215 node ids, byte for
  byte. Each test file's taint no longer starts from a pass over every tainted name, `key_hits`
  looks up a token or uses `str.find` instead of one regex scan per key, and each unit is walked once.
  The numbers are in `docs/baseline/perf-023-tests-cold.md`; `tests/ci/test_nodes_scale.py` pins
  the shape of the fix.

### changed

- CI is one workflow with one gate (card 1485): `select` plans the jobs
  for the commit (`ci/gate_plan.py plan`), every job runs only when
  planned, and the final `ci_gate` job (`needs:` every job, `if: always()`)
  is red unless the results match the plan. The strict hygiene gate,
  PR-text check and Validator checks run inside it. `ci/ci_gate.py`,
  `ci_gate.yml` and `hygiene_gate.yml` are removed.

## 0.2.2 - 2026-12-04

### added

- `rco fingerprint`: hashes a function's output per key over a fixed corpus, for a
  `[[tests.fingerprint]]` entry, so a change to shared code that leaves the output
  the same runs only the scope's own tests. It replaces RCO's
  `ci/scan_fingerprint.py` with the same hashes. See the adoption guide.

- Merge queue: `ci/queue_batch.py` (card 1477) picks which armed pull requests
  enter the merge queue together. It asks `rco merge-check --order` which of
  them overlap each other or what is already queued, keeps a non-overlapping
  group (up to 4), and holds the rest (auto-merge off, label `queue-hold`) until
  the batch ahead lands. Without a clear rco answer it arms one at a time, only
  when the queue is empty. Dry run by default; `--apply` changes pull requests.

### changed

- Speed: the facts store keeps Trees, the cut of each Python file, and
  the per-file index facts of PHP, Ruby, C#, Kotlin and Java, so a later
  command does not extract them again. Uncached import edges run on the
  worker pool. `rco map` reads the working tree once and builds its JSON
  once when counting tokens. Measured wall time (median, 2026-12-04,
  America/Los_Angeles): on urfave/cli, cold `rco tests` 4.09 s to 1.23 s,
  cold `rco forest` 4.34 s to 2.01 s, cold `rco map --preload` 11.02 s to
  5.03 s; on laravel-framework, a warm `rco forest` 15.21 s to 1.51 s,
  cold `rco map --preload` 47.39 s to 26.57 s. Peak RSS can rise where
  work moves to the worker pool (cold preload on urfave/cli, 73 MB to
  217 MB). The full table is `docs/baseline/perf-022.md`.

- CI: Windows runs on every merge into main. The `pytest_windows` job
  runs the full Windows suite on a pull request or merge-queue entry
  whose base is `main`. `continue-on-error` is off, and `ci_gate`
  requires a green run, so a red result blocks the merge. Card pull
  requests and merge-queue runs into `release/*` do not run it.

- `rco tests`: a comment-only change to a Python file now selects 0
  tests. 0.2.1 selected the importer. That matches the default direct
  set.

- Known: a cold `rco tests` on django is slower than in 0.2.1. Card
  1480 tracks the fix for 0.2.3.

## 0.2.1 - 2026-12-03

### added

- Protocol Buffers: `.proto` Trees (package, import, options, message
  fields, enums, services and rpcs) and import edges; `probe:proto` keys
  the `protoc` and `buf` versions and the well-known types (card 1427).
  On feast-dev/feast at `1c6641b36`, 30 commits that touch a `.proto` or
  `.pyi`: 66.0% total and 87.7% median saving (3.8% and 0.0% before).
- Generated stubs and Python stub files: a `.proto` change selects the
  tests that import the generated code or name a stub the tree does not
  hold; a `.pyi` change selects importers and type-checker tests;
  graphql-codegen outputs link their schema and documents (card 1428).
  On numpy/numpy at `660310cc4d`, 30 commits that touch a `.pyi`: 4.2%
  total and 1.1% median saving (0.0% before). A test that runs mypy
  links every `.pyi`, which keeps the numpy figure low.
- Terraform and OpenTofu are a language (card 1429): `.tf`, `.tofu` and
  `.tfvars` files, and `*.tftest.hcl` test files. Trees hold variables
  (type, default or required), outputs, module calls (source, version,
  the inputs passed), resources, data, locals, required providers and
  `terraform test` runs. Forest edges follow references to the declaring
  file of the same module, local module sources, `${path.module}` files,
  and a test file to the module it runs against; `rco diff` reads them.
  `rco tests` selects the test files that reach a change, and every test
  when Terratest, kitchen-terraform or Python `tftest` drive the modules.
  The environment digest reads `terraform version -json`, the `TF_*`
  variables, `.terraform.lock.hcl` in each tested module, and
  `probe:terraform` for remote modules that are not pinned. On
  terraform-aws-eks at `25c846a`, Terraform only: 60.8% (median of arms);
  on aws-ia/terraform-aws-vpc at `afe3b07`: 57.1%, and 26 of its 36
  commits with `terraform test` files select tests instead of running
  every one ([Terraform replay](docs/baseline/lang-terraform.md)).
- C and C++ (card 1368): header declarations in the Tree, `#include`
  edges in the Forest (include directories from CMake, Makefile `-I` and
  meson), a header's same-stem source and the files one CMake command
  builds, and `rco tests` selection for `*-test.cc`, `test_*.c` and the
  like. On fmt's newest 120 commits it has 0 misses against a link-level
  truth, where release/0.2.1 before it skipped every test on 28 of them. A
  repo whose CI runs a script test suite (`runtest`, `tclsh`, `bats`,
  `pytest`, `prove`) runs every test on a C change.
- `rco merge-check --planned FILE` (card 1229): a claim-time hint that
  compares a card's planned file list with other claimed cards' lists
  (`--others`) and with open branches' changed files, naming the same
  files, the same source modules, and modules that depend on each other in
  the Forest. Deterministic, no LLM, exit 0 whatever it finds, never a merge
  order. The events line records `planned`, `compared`, `flags` and
  `flagged`, and `docs/design/merge-planning.md` says how the weekly count
  of claim-time flags is read.
- Vue, Svelte and Astro components (`.vue`, `.svelte`, `.astro`; card
  1426). The JS/TS scanner and import rule read each `<script>` block and
  an Astro file's frontmatter; `src=` blocks and `<style>` `@import` add
  edges, and a `component` node lists props and events. `rco tests`
  follows imports through components: on element-plus `8eb137f`, 30
  touched `.vue` files missed 121 test files that `vitest related` lists
  before (12 of 30 probes; 4 more ran every test) and none after; on
  skeleton `d1739ef`, 25 `.svelte` files missed 700 before and none
  after. The selection fixture tests/fixtures/select/sfc (vitest with
  Vue, Svelte and Astro) misses none of its 9 mutations' failing tests;
  release/0.2.1 missed 3 and ran every test for 3. Replay, component
  files only: element-plus 30.3%, starlight 12.8%, skeleton 4.5% (median
  of arms).

- COBOL (card 1371): programs, paragraphs, `ENTRY` points and level 01 and
  77 data items in the Tree (fixed and free format), `COPY`, `CALL "name"`
  and `EXEC CICS LINK`/`XCTL` edges in the Forest (through `PROGRAM-ID`),
  and `rco tests` selection. A changed COBOL file read whole against rco's
  outlined parts on carddemo: 76.5% (median of arms, 7 commits, 0 worse);
  on cobol-programming-course 44.4% (66 commits, 10 worse). Its selection
  fixture, run with GnuCOBOL, has 0 misses.

### fixed

- `rco merge-check` reads the same CI text as `rco tests` (card 1436): its
  plan path now passes the HEAD CI config and Makefile text, and the head
  test sources, to the selection, so a Dockerfile or compose change counts
  as a file whose readers are unknown when the CI or a test names docker,
  podman, buildah, kaniko or testcontainers. Before, the plan never saw
  that text and missed the rule `rco tests` applied (card 1434). Fixture
  dockerfiles stay excluded.
- Shell files get their functions in the map again when a string holds a command
  substitution with its own quotes (`"$(a "$b" 'c')"`), when a case pattern escapes a
  quote (`*\'*`), or when one `{ ... }` group wraps the whole file (`nvm.sh`). Before,
  the scanner read the rest of such a file at the wrong brace depth, so nvm's
  `nvm.sh` (7,637 lines, 162 functions) had a module node and no function nodes. On
  nvm at `a549731`, `rco baseline --last 10` counted 451 tokens for rco (an empty
  outline) against 203,410 for grep; with functions it counts 19,099. The shell
  extractor version moves to 3 and the goldens are regenerated (card 1423).
- `os_version` in the environment digest no longer includes the kernel
  (`platform.release()`) (card 1420). It still keys on the Linux
  distribution and release from `/etc/os-release`, and the macOS and
  Windows versions. GitHub's pull_request and merge_group jobs for the
  same tree often ran on different kernel builds, so a pass record never
  skipped in the queue (nine merge-queue runs on release/0.2.0, digests
  differed only in `os_version`). A distro release change still reruns
  the tests.
- `rco tests` on Go: a change selects the tests of its own package, which
  compile with it and import nothing. Before, the Go selection fixture
  (card 1425) selected no test for any of its 4 mutations; now it selects
  every test that failed.
- Swift import edges see names used inside a string interpolation
  (`"\(Tax.of(x))"`); the Swift fixture missed 2 failing test files
  before. The Swift extractor version moves to 3, so cached edges are
  rebuilt.
- Compose files that share an `x-` block through YAML anchors (card
  1430): `build: *build`, `image: *img` and merge keys (`<<: *common`,
  `<<: [*a, *b]`, an anchor alone on the line below its key) read as if
  written in each service, so the service's Dockerfile, `env_file` and
  base image are seen. Before, the alias read as nothing: on
  getsentry/self-hosted, netbox-docker, apache/airflow and
  awesome-compose, 59 of 168 services read differently from PyYAML in
  the fields rco uses (image, build, depends_on, env_file, extends);
  now 0.
- `probe:docker` keys the base images on a plain runner too when the tests
  run in containers (the CI config, top-level Makefile or a test file
  names docker, podman, buildah, kaniko or testcontainers), and then also
  the engine version and, with a Compose file, the Compose version. Before,
  a job that ran `docker compose run tests` on a plain runner kept one
  fixed value, so a base image moved under the same tag skipped the tests.
- `ci_gate` retries a dropped GitHub connection (RemoteDisconnected, a
  reset, a timeout, a 429 or a 5xx) with backoff, and keeps polling after a
  failed poll instead of failing the gate (card 1435). It failed twice on
  #202 on a dropped connection; a real API error such as a 401 or 404 still
  fails at once.
- JavaScript env digest (card 1440): with no committed lock, Yarn
  Plug'n'Play's `.pnp.cjs` and the files of a package linked from outside
  the tree (`npm link`, `pnpm link`) are read, so a PnP resolution change
  or a linked package's code edit at the same version reruns the tests
  (J18, J19, J20: false skip before, full after). A Bun-only or Deno-only
  runner with no `node` on PATH stays detected (J16, J17: envnone before,
  skip after) and its version still moves the digest; `node --version`
  moves from its own `cmd:` component into `probe:js`, so 0.2.0 JS records
  do not match once.
- Env digest, toolchains outside PATH (card 1442): the JDK an
  `org.gradle.java.home` in `gradle.properties` names (the tree's or the
  Gradle user home's) is run with `java -version`; the install
  `DOTNET_ROOT` names is read by `probe:csharp` (`dotnet --version`,
  `dotnet --list-sdks`); `probe:swift` and `probe:c` read the Xcode and SDK
  versions on macOS (`xcodebuild -version`, `xcrun --show-sdk-version`);
  `probe:c` also reads `gcc`, `clang` and `pkg-config` versions and every
  library `pkg-config` lists, each `absent` when not installed; the MSBuild
  properties `Configuration`, `Platform`, `TargetFramework` and
  `RuntimeIdentifier`, every `BUNDLE_*` variable, `PKG_CONFIG_LIBDIR`,
  `DEVELOPER_DIR` and `SDKROOT` are default components; a Ruby gem loaded
  from a directory outside the tree (a `path:` gem) is read by its files'
  path, size and modification time when the tree has no `Gemfile.lock`.
  Records from 0.2.0 do not match for these languages once. Cargo
  features, `cargo +TOOLCHAIN` and `--config`, PHP `-d`, Python extras and
  test-only variables given on a command line, Gradle toolchain downloads,
  other MSBuild properties and libraries with no `pkg-config` file stay
  documented under "What is not detected", each with a test that pins it
  (`tests/ci/test_env_nonpath.py`). The JDK `org.gradle.java.home` names,
  `gcc`, `pkg-config` and `env:BUNDLE_*` have tests that run the real tools.
  The Xcode SDK, a .NET SDK via `DOTNET_ROOT`, `clang` when it is installed,
  and a Ruby path gem's files are listed under "Untested" in
  docs/guide/test-environments.md: this box and the Ubuntu runners do not
  have `xcodebuild`, `dotnet`, `clang` or Bundler, and a faked command is
  not a substitute.
- A prose write for a module's superseded TreeHash no longer becomes its
  newest prose (card 1354). Two `rco map --preload` runs at once could
  leave a module reading stale with nothing queued to repair it, which made
  `test_concurrent_updates` fail about 3 times in 100 under load (4 of 128
  runs); the store now writes drained prose only while the pointer still
  shows that TreeHash, in the write's own transaction (0 of 192 runs after).
- The workflow `rco init --ci-tests` writes runs nothing only when `rco tests`
  says select none (card 1419). A selection with no test node runs its test
  files, and one with neither runs every test; before, an empty node list ran
  zero tests and recorded the tree green. The CI job summary now says why a
  pass record did not skip a run, and the job log lists the environment
  digest and its components before and after the tests (card 1420): in the
  nine merge-queue runs #201 to #210 on release/0.2.0 the lookup found the
  PR's own record every time, and none of them skipped.

### changed

- 0.1.6 dogfood findings (card 1278). `rco diff --format markdown` lists
  changes in test files in their own `Test symbols` section after the
  others, with their count in the headline; the JSON and the exit code are
  unchanged. A changed code file with no contract change is named in one
  line of the markdown and as `body_only` in the JSON, because the diff does
  not read inside bodies or settings values; it never sets exit 1. The
  workflow `rco init` writes also posts the report as the summary of a
  neutral check run named `rco-report` (`checks: write`, skipped for a
  fork's pull request), so a bot can read it; a job summary is not
  readable through the API.
- `rco init` writes the workflow with Node 24 action pins: checkout v7.0.1,
  setup-python v7.1.0 and cache v6.1.0, the same shas this repo's CI uses.
  The old pins (v4.4.0, v5.6.0, v4.3.0) run on Node 20 and made a cold
  adopter's first run print a deprecation warning (card 1230, measured from
  each action's `action.yml`).
- The wheel metadata has an `Adopting rco` project URL, and the README links the
  adopting guide by absolute URL, so the PyPI page reaches the one guide a cold
  adopter needs (card 1230, fix-forward A; the other four fix-forwards were
  already in the guides).
- `rco map` JSON is shorter, with the same facts (schema `rco.agentmap/2`;
  the same change ships in 0.2.0): `lines: [begin, end]` replaces
  `line_begin` and `line_end`; a node leaves out `module` when it equals its parent's; `hash` replaces
  `module_hash` (on a tree) and `tree_hash` (on a forest entry and its
  prose); `extractors` is written once on the map, not on every tree. On
  `rco map --for src/rco/registry.py` the JSON went from 101,711 to
  78,086 bytes (31,381 to 23,974 o200k tokens). The stored Tree
  (`rco.tree/1`), its TreeHash and `rco tree` are unchanged, and the
  Markdown map is unchanged. `--list`, `--search`, `--get` and the three
  map-lookup scripts read the new form and fill in an omitted `module`;
  a `rco.agentmap/1` map is refused.
- The README line-count test is dropped. The README stays a product
  page by review, not a line count. Tests still check that every
  command the README names exists, and that the command table matches
  `rco --help`.

- `rco map`, `rco tests` and `rco merge-check` print a measured record
  line on stderr (`rco: map 4.1k tok vs 38k (12 files)`,
  `rco: tests 14/212` or `rco: tests run_all N/N (reason)`,
  `rco: merge-check 0 overlaps`), always, including when `.rco/` exists.
  `rco map` compares tokens of `parts` against the `--for` files, not
  whole-JSON `used`. `rco tests` JSON keeps `all_tests`. The agent block
  from `rco init --agents` asks a desk to paste the line into the PR
  body.
- `rco map` with worker processes no longer scans each file a second time
  for its import edges: the workers hand their scans back (card 1437), and
  Go edges find a package's file from one index instead of walking every
  path per import. Output is unchanged. Cold maps (median of 5 to 9 runs):
  GitHub cli 5.4 s to 2.1 s, vite 2.9 s to 2.1 s, ripgrep 1.7 s to 1.3 s,
  the-mill 3.7 s to 3.2 s; warm maps are unchanged.
- `rco tests` selection for a changed test class body (a class attribute,
  a class-level mark) is that class's node, `path::Class`, and a changed
  module-level `pytestmark` runs its file whole with that reason (card
  1421).
- `rco tests --format json` adds `why`: each selected test file and node
  ID with the reason it was picked, such as the import chain to the
  changed file or the changed names a test uses (card 1414).
- Go with no go.sum (go.mod requires a module, nothing downloaded): when
  `go list -m all` fails, the env digest reads the modules the packages
  and their tests use (`go list -deps -test ./...`), so a tree whose
  required modules no package imports is detected instead of always
  running (G3: envnone before, skip after when nothing moved); when that
  fails too, `go test` cannot build either and the tests still run. A
  module replaced by a local directory outside the tree is read by path,
  size and modification time (card 1439).
- With no dependency manifest in the tree (no pyproject, setup.cfg,
  requirements or Pipfile), `probe:python` keys the distributions the
  tree's files import, with their closure, instead of every installed
  distribution (card 1438). Installing an unrelated package no longer
  reruns the tests (P9: full before, skip after); a bump of an imported
  package, an import that appears later, and an in-tree venv change still
  run them. A file that loads a module by name keeps the old behavior.
- CI: a `windows-latest` job (`pytest_windows`) runs the tests `rco tests`
  selects, with the same path map as the ubuntu `pytest` job. It is not a
  required check: `continue-on-error` is set, and `ci_gate` ignores it
  until the job is green and stable (card 1225).

### docs

- The README's fallback row says how a dropped language is recorded, with the
  four fields of the concept taxonomy (card 1370). A test pins the four field
  names. The planned row is gone: every language card for 0.2.1 has shipped.
- `docs/baseline/map-era-baseline.md`: `rco baseline` and `--grep` since
  2026-11-01 on this repo, the-mill and md2xarticle, with the gaps the command
  cannot measure (cards 1405 and 1341).
- `docs/baseline/lang-measurement.md`: the pinned repository set, fallback
  bytes per extension, test-selection misses per language, and the measured
  cause of the shell result (card 1423).

### tests

- Tests pin the 0.2.0 JVM leftovers: Gradle without a lock in every
  project (V5a, V5c) and a Maven SNAPSHOT from outside the build (V6)
  stay not detected and run; every project locked (V5b) skips; a second
  .NET runtime with the same SDK (C4) still goes full (card 1441). The
  after harness was re-run on Linux, windows-latest (run 47185476642),
  macos-latest (arm64) and macos-15-intel (run 47189252674): V5a, V5c
  and V6 were envnone/full, V5b skipped, V3 JAVA_HOME and Swift S0-S2
  matched on both macOS runners, and C4 was not re-installed on the
  runners (the unit test pins it).
- tests/test_selection_fixtures.py: every language the README lists with
  test selection has a fixture in tests/fixtures/select/ whose failing
  tests were measured by running its own suite, and `rco tests` must miss
  none of them (card 1425). Across the 11 languages and 48 mutations:
  0 misses (8 before the two fixes above).
- tests no longer install PyYAML from the network at test time (card 1306).
  `tests/test_init.py` imports yaml from the `test` extra (`pyyaml==6.0.3`)
  that CI installs, and skips the parse check with a reason when yaml is
  not importable.
- Go: tests pin that `go test -race` or `-tags` typed on a command line is
  not seen, with the workarounds the guide now names: `GOFLAGS`, a matrix
  key, or the test command kept in a workflow or Makefile (card 1439).
- Symlink tests skip with a reason when `os.symlink` is refused (Windows
  needs Developer Mode or admin). `tests/test_spin_run.py` skips when
  `bash` is not on PATH (card 1225).

### added

- `rco baseline --tasks` prints `rco.baseline.tasks/1`: tokens, steps,
  re-scans, density and correctness for five fixed tasks (find a definition,
  which tests to run, can a branch merge, contract changes, merge order),
  rco against grep or git, each checked against a truth answer from git or
  ctags (card 1418). It is a modeled agent, not a live agent run: rco is
  charged only for the JSON fields a task reads. `rco baseline` and
  `--grep` are unchanged. The README proof section now cites its output
  (`docs/baseline/rel021-tasks-c082ebd.md`).

## 0.2.0 - 2026-12-03

Four changes ship in 0.2.0:

- card 1422: a pass record is keyed on the git tree and the test
  environment, so `rco tests --passed` skips or narrows a run only with
  a record from the same runtime, OS, CPU arch, libc, resolved
  dependencies and CI matrix leg;
- card 1432: the environment also keys on the container image the run
  is in, so a base-image bump on the same tree runs the tests again;
- card 1424: Rust import edges follow each crate's module tree, `use`
  paths and `pub use` re-exports;
- the README opens with a language table, and the PyPI summary and
  keywords name the shipped languages (#198).

C, C++ and COBOL move after 0.2.0.

### fixed

- `ci_gate` retries a dropped GitHub connection (RemoteDisconnected, a
  reset, a timeout, a 429 or a 5xx) with backoff, and keeps polling after a
  failed poll instead of failing the gate (card 1435). It failed twice on
  #202 on a dropped connection; a real API error such as a 401 or 404 still
  fails at once.
- A prose write for a module's superseded TreeHash no longer becomes its
  newest prose (card 1354). Two `rco map --preload` runs at once could
  leave a module reading stale with nothing queued to repair it, which made
  `test_concurrent_updates` fail about 3 times in 100 under load (4 of 128
  runs); the store now writes drained prose only while the pointer still
  shows that TreeHash, in the write's own transaction (0 of 192 runs after).
- The workflow `rco init --ci-tests` writes runs nothing only when `rco tests`
  says select none (card 1419). A selection with no test node runs its test
  files, and one with neither runs every test; before, an empty node list ran
  zero tests and recorded the tree green. The CI job summary now says why a
  pass record did not skip a run, and the job log lists the environment
  digest and its components before and after the tests (card 1420).
- `os_version` in the environment digest no longer includes the kernel
  (`platform.release()`) (card 1420). It still keys on the Linux
  distribution and release from `/etc/os-release`, and the macOS and
  Windows versions. A distro release change still reruns the tests.

### changed

- `rco map` JSON is shorter, with the same facts (schema `rco.agentmap/2`):
  `lines: [begin, end]` replaces `line_begin` and `line_end`; a node
  leaves out `module` when it equals its parent's; `hash` replaces
  `module_hash` (on a tree) and `tree_hash` (on a forest entry and its
  prose); `extractors` is written once on the map, not on every tree. On
  `rco map --for src/rco/registry.py` the JSON went from 101,711 to
  78,086 bytes (31,381 to 23,974 o200k tokens). The stored Tree
  (`rco.tree/1`), its TreeHash and `rco tree` are unchanged, and the
  Markdown map is unchanged. `--list`, `--search`, `--get` and the three
  map-lookup scripts read the new form and fill in an omitted `module`;
  a `rco.agentmap/1` map is refused.
- The environment test matrix no longer drops a component's test when the
  component is dropped from the registry: the default components are pinned by
  name, and `php -m`, `dotnet --list-runtimes`, `go list -m all` and the other
  runtime and installed-set commands each have a test that fails without them
  (Validator's fold finding on card 1422).
- `rco tests` reads, parses and scans each file once per run when base and
  head share it, instead of once per side (card 1431). Output is unchanged;
  warm runs on the-mill went from 9.7 s to 7.0 s, and cold runs on ripgrep
  from 3.5 s to 1.8 s.
- A pass record is keyed on the git tree and the test environment (card
  1422): `rco tests --record` prints
  `rco-passed-<tree>[-<parent>[-<parent>]]-env<digest>`, and
  `rco tests --passed` uses only records with this run's digest, so a pass
  on Python 3.11 never skips the same tree on 3.13. The digest covers os,
  arch, libc, the matrix leg (`RCO_TESTS_LEG`) and, for each language with
  tests in the tree, its runtime probe and resolved dependencies
  ([test environments](docs/guide/test-environments.md) has the table per
  language). rco.toml `[tests.env]` adds or replaces components. A
  component rco cannot read makes the record `envnone`, and nothing is
  skipped. Records from 0.1.x carry no digest and are not used: the first
  run after the upgrade runs the usual selection. `rco init --ci-tests`
  writes a matrix workflow (os, Python version) with one record per leg.
  `tests/ci/test_env_matrix.py` checks every shipped language against
  each component (runtime, implementation, os, arch, libc, lock, installed
  set, matrix leg, opted-in env var, undetectable): a change never skips,
  the same environment does.
- The environment digest keys on the container image on every run (card
  1432), next to os, arch, libc and the OS version. `RCO_CONTAINER_IMAGE` names the image
  and must carry a digest (`IMAGE@sha256:...`; a tag alone is not an
  identity). Without it, rco checks `/.dockerenv`, `/run/.containerenv`,
  the `container` variable, PID 1's cgroup and the `/etc/hostname` mount,
  and reads podman's image id. Not in a container is the value `none`,
  so the run stays detected; in a container whose image rco cannot name
  the record is `envnone` and every test runs. The workflow
  `rco init --ci-tests` writes has a commented `container:` and
  `RCO_CONTAINER_IMAGE` pair for a pinned image.
- The environment defaults no longer miss languages or locks (card 1422,
  from a real-tool check of release/0.2.0): a language gets its probes
  when the tree has one of its source files or manifests, not only a test
  file rco recognizes (Rust's inline `#[cfg(test)]` tests, Django's
  `tests.py`, `check_*.py`, mocha's `test/*.js`; fixture and vendored
  directories do not count), and `rco init` writes those defaults. Only a
  lock file at the tree root keys the dependencies: a lock in a fixture or
  in one sub-package no longer stands in for the project's. A new
  every-run component, `os_version`, keys on the macOS and Windows versions
  and `/etc/os-release` `ID` and `VERSION_ID`, so a runner image upgrade
  under the same label runs the tests. The kernel (`platform.release()`) is
  not included: GitHub's pull_request and merge_group jobs often land on
  different kernel builds of the same image (card 1420). Probe output drops Go's
  `go: downloading` lines and reads the checkout's absolute path as
  `<top>`, and an empty variable counts as unset, so these no longer
  rerun tests for nothing. The workflow `rco init --ci-tests` writes
  detects the environment at most twice per job (the selection, and the
  record after the tests), down from four times. `probe:LANG` runs a
  language's own probe function, for an environment one command line
  cannot read.
- JavaScript, Ruby and PHP environments no longer hide changes that alter
  test results (card 1422, from a real-tool check of release/0.2.0). The
  defaults add `NODE_OPTIONS`, `NODE_ENV` and `NODE_PATH`; `RUBYOPT`,
  `RUBYLIB`, `GEM_HOME`, `GEM_PATH` and `BUNDLE_WITHOUT`, `BUNDLE_WITH`,
  `BUNDLE_PATH`, `BUNDLE_GEMFILE`, plus Bundler's `.bundle/config`; and
  `PHP_INI_SCAN_DIR`, `PHPRC`, `XDEBUG_MODE`, `XDEBUG_CONFIG`, plus every
  effective ini setting, so a changed file in the scan directory counts.
  With no lock at the tree root, JavaScript's installed set is read from
  `node_modules` (each root and workspace package, npm, Yarn, pnpm and Bun
  layouts) instead of `npm ls`, which exits 1 for a missing or
  out-of-range dependency and made the record `envnone`; Ruby's also lists
  the bundle (`bundle list`), which sees `vendor/bundle` and `BUNDLE_PATH`
  where `gem list` does not. A tree with Bun or Deno files also keys on that
  tool's version, and `deno.lock` is a lock. A new `TestEnv.installed_probe`
  function reads an installed set one command cannot.
- Java, Kotlin, C# and Swift environments (card 1422, from the real-tool
  check): `probe:java` reads `$JAVA_HOME/bin/java -version` (Gradle and
  Maven start that JDK, not PATH's) and the Gradle user home's
  `gradle.properties` and `init.d`, and `GRADLE_OPTS`,
  `ORG_GRADLE_PROJECT_*`, `MAVEN_OPTS` and `MAVEN_ARGS` are defaults. Gradle and
  NuGet locks count only when every project has its own: the root's, or one
  project's, no longer stands in for the rest. Maven, which has no lock, is
  keyed on `mvn dependency:list` and `mvn --version` instead of always
  running (a SNAPSHOT from outside the build stays not detected). C# adds
  `dotnet --list-runtimes`, the roll-forward, host-environment and
  globalization variables, and without locks the set `dotnet restore`
  resolves (`dotnet list package --format json`). Swift without a committed
  `Package.resolved` is keyed on the pins `swift package resolve` writes.

- `[tests.env]` `env:NAME` takes a `*` pattern (card 1433):
  `env:CARGO_PROFILE_*` hashes every set variable whose name matches,
  with its value, for flag families that have no one name.

- Rust and Go env defaults cover what the card 1422 env check saw change
  test results with the digest unchanged (card 1433). Rust: the rustdoc
  flags, the target, `RUSTC` and its wrappers, `RUSTC_BOOTSTRAP`,
  `RUSTUP_TOOLCHAIN`, every `CARGO_TARGET_*_*`, `CARGO_PROFILE_*` and
  `CARGO_UNSTABLE_*` variable, and cargo's config files outside the tree
  (`probe:rust`), where a flag variable set but empty is told apart from
  unset, since cargo then drops `build.rustflags`. A crate with no
  committed `Cargo.lock` keys on `cargo metadata`, so it can skip instead
  of always running. Go: the cgo flags, `CXX`, `GOARM`, `GO386`,
  `GOFIPS140`, `GODEBUG` and `GOWORK`. Every run: `TZ`, `LC_ALL`, `LANG`.
- Python's environment probe reads what the tests run with (card 1422):
  `probe:python` runs in `python` on PATH (`python3` when there is none)
  and in every in-tree venv (`.venv`, `venv`, `.tox/*`, `.nox/*`), and
  hashes the version and flags, the closure of the dependencies the tree
  declares (pyproject.toml, setup.cfg, requirements*.txt, Pipfile, plus
  pytest and its plugins), every `.pth` file and `sitecustomize`, and the
  files of editable installs and PYTHONPATH directories outside the tree.
  An editable sibling package edited in place, a `.pth` hook, or a tox
  venv's upgrade now runs the tests; installing a package the project
  does not declare no longer does. `PYTHONHASHSEED`, `PYTHONOPTIMIZE`,
  `PYTHONPATH` and `PYTEST_ADDOPTS` are in the defaults.

### added

- Rust import edges follow each crate's module tree the way rustc builds
  it (card 1424): `mod x;` maps to `x.rs` or `x/mod.rs`, including
  inline `mod` blocks and `#[path]`. `use` paths (`crate::`, `self::`,
  `super::`, child modules, workspace crates, brace groups) walk that
  tree, and `pub use` re-exports (including `pub(crate)` and
  `pub extern crate`) reach the file that holds the name. On ripgrep at
  `3e85c6c`, 77 of 105 `.rs` files have an import edge (was 37 of 105).
  The rust digest also keys on `RUSTFLAGS`, `CARGO_ENCODED_RUSTFLAGS`
  and `CARGO_BUILD_RUSTFLAGS`; cargo features given only on a command
  line stay undetected unless added with `env:NAME` or a matrix key.
- Docker is a language: Dockerfiles (`Dockerfile`, `Dockerfile.*`,
  `*.Dockerfile`, `Containerfile`) and Compose files (`compose.yaml`,
  `docker-compose*.yml`) are picked by file name. Trees hold build stages,
  base images, COPY/ADD, RUN, ARG/ENV and ENTRYPOINT/CMD, and Compose
  services with build, image and depends_on. Forest edges follow COPY/ADD
  sources in the build context and a Compose file to its Dockerfiles,
  `env_file`, `include` and `extends`; `rco diff` reads both. `rco tests`
  runs every test for a Docker file change when the CI config, the
  top-level Makefile or a test file uses containers, else the tests that
  read the file. `probe:docker` keys the environment on each base image by
  digest when the run is in a container (`@sha256:` is pinned; a tag is
  resolved by `crane`, `skopeo` or `docker buildx imagetools`; none: the
  tests run). On docker/awesome-compose at `2fee7d3`, Docker only: 18.0%
  (median of arms), per-commit median 0.0% (65 of 121 ties)
  ([Docker replay](docs/baseline/lang-docker.md)).

## 0.1.9 - 2026-11-30

The nine commands are `map`, `tree`, `forest`, `diff`, `tests`,
`merge-check`, `baseline`, `verify` and `init`. The former names
(`pack`, `affected`, `live`, `metrics`, `update`) are usage errors that
name the current commands. CI selects pytest with `rco tests` and
path-selected jobs; SPIN and the README ledger run only when a release
branch folds into main. Java, C#, Kotlin, PHP, Ruby, CSS and Swift join
the shipped languages.

### added

- CI never reruns tests on code that already passed. `rco tests --record`
  prints `rco-passed-<tree>[-<parent>[-<parent>]]` for a commit; CI saves
  it after the tests pass. `rco tests BASE HEAD --passed RECORD...`
  selects nothing when a record's tree is HEAD's tree, otherwise only the
  tests for the diff from the nearest green tree (a PR's tested merge
  commit, which no branch keeps, is rebuilt from its parents with `git
  merge-tree`), otherwise BASE..HEAD; the JSON adds `passed`. Keyed on
  the git tree, so squash, rebase and merge commits, the merge queue and
  the push after a merge all reuse a pass. `rco init --ci-tests` writes
  `.github/workflows/rco-tests.yml` that does it; this repo's pytest job
  does the same. PR #190's merge-queue run ran 934 tests in 4m45s after
  its pull request had passed them; with that record, `--passed` selects
  48 test files (197 test IDs) there, as the base had moved 6 files. In
  the queue the lookup finds the PR head from the queue commit's second
  parent or the PR number in the queue branch name (`pull-requests:
  read`).
- `rco tests` selects test functions: the JSON report adds `nodes`, the
  pytest node IDs (`path::test_fn`, `path::Class::test_fn`) whose code
  reaches a changed function, class, import or module-level name, and
  `whole`, each test file that runs whole and why (a fixture, conftest,
  module-level code, a computed import, `indirect=` parametrize, a
  non-Python change). `--list` prints those node IDs one per line, so
  `pytest $(rco tests --list)` and `rco tests --list --out FILE` then
  `pytest @FILE` run exactly them; run-all lists every test file, and a
  docs-only change prints an empty line (card 1410)
- `rco tests` selects every test that walks or globs the directory a
  changed file lies in (`SRC.rglob("*.py")`, `os.walk(ROOT / "src")`), read
  off the AST from `__file__`, `Path()` and `os.path`, and the JSON adds
  `scans`. A new module no longer skips the test that checks every module
  (card 1410)
- `rco tests` precision: a comment or docstring that names a file is not a
  read, and in a file that builds no path inside the repo neither is a dict
  key or `tmp_path / name` (a fixture tree it writes). A docs-only change
  on release/0.1.9 went from 105 test files (654 nodes) to 14 (45) (card 1410)
- `rco tests` precision: a method is reached only as an attribute (`x.run`,
  not a bare `run`), and taints its class only when code that does not name
  it runs it (a dunder, or a base from outside the repo such as
  `argparse.ArgumentParser`). An import uses the names it takes, not its
  module path. A deleted or renamed test file seeds nothing, and an import a
  file drops reaches past it only through an importer that takes the name
  from it. For 587cb33 (a lookup moved into core/maplookup.py and its test
  file renamed) the nodes went from 313 to 172 (card 1415)
- `rco pack --for` adds a Call sites section: the first use, in each file
  that imports a --for file, of every public name of that file whose
  contract changed. On a working tree the change is measured against
  HEAD; `rco replay` measures it against the commit's parent. Importers
  that hold a call site count toward the scaled budget, and the lines are
  cut after Tree nodes. A pack with no changed public name is unchanged
  (card 1360)
- a deterministic TF-IDF plus logistic regression concept model, scored
  against the no-ML `names` baseline on the same held-out splits:
  structured micro F1 is 0.424 against 0.602, and flat is 0.343 against
  0.489, so no concept is marked dropped. the trainer and the model file
  stay out of the rco package; no new dependency (card 1376)

- Java: signatures in the Tree (classes, interfaces, enums, records,
  annotations, methods, constructors, fields and constants, public and
  protected only) and import edges through packages and any source root,
  so the pack, `rco replay` and `rco metrics measure` see Java files and
  their importers. A deterministic scanner, no new dependency. The
  replay on google/guava (85% median saving, 0 losses over 43 commits)
  is in `docs/baseline/lang-java.md` (#115, card 1362)
- C#: signatures in the Tree (classes, structs, interfaces, enums, records,
  delegates, methods, properties, events, indexers, operators, constants;
  public, protected and protected internal only) and edges through `using`,
  namespaces and `.csproj` project references, with the same scanner and the
  shared brace helpers. The replay on JamesNK/Newtonsoft.Json (84% median
  saving, 0 losses over 37 commits) is in `docs/baseline/lang-csharp.md`
  (#116, card 1363)
- Kotlin: signatures in the Tree (classes, interfaces, objects, enums,
  annotations, typealiases, functions, extension functions, properties and
  constants; not private, not internal) and import edges by each file's
  package line, with Java and Kotlin seeing each other, so the pack,
  `rco replay` and `rco metrics measure` see Kotlin files and their
  importers. The replay on square/okhttp is in `docs/baseline/lang-kotlin.md`
  (#117, card 1364)
- PHP: signatures in the Tree (classes, interfaces, traits, enums, methods,
  properties, constants and functions, not private) and edges from `use`,
  names in the same namespace and literal `require` paths, resolved
  through composer.json psr-4, so the pack, `rco replay` and `rco metrics
  measure` see PHP files and their importers; `rco affected` treats
  `composer.json`, `composer.lock` and `phpunit.xml` as build files and
  `*Test.php` or `tests/` files as tests. The replay on
  laravel/framework is in `docs/baseline/lang-php.md` (#118, card 1365)
- Ruby: signatures in the Tree (classes and modules by full constant path,
  methods, `self.` methods, attributes, aliases and constants; not
  private) and edges from `require_relative`, `require`, `autoload` and
  `load` with literal paths (load paths from `lib/`, the gemspec
  `require_paths`, and `$LOAD_PATH` or `-I` entries in the Gemfile,
  gemspec or Rakefile) and from constants resolved by Ruby's lexical
  lookup, so the pack, `rco replay` and `rco metrics measure` see Ruby
  files and their importers; `rco affected` treats `Gemfile`,
  `Gemfile.lock`, `*.gemspec`, `Rakefile` and `.rspec` as build files and
  `*_spec.rb`, `*_test.rb`, `spec/` or `test/` files as tests. A
  hand-written scanner, no new dependency. The replay on rubocop/rubocop
  (33% median saving, 0 losses over 317 commits) is in
  `docs/baseline/lang-ruby.md` (card 1366)
- Swift: signatures in the Tree (classes, structs, enums and their cases,
  protocols, actors, extensions, typealiases, functions, initializers,
  subscripts and properties; `open`, `public` and `package` only) and
  edges through SwiftPM targets read from Package.swift as text (no Swift
  is run): `import M` and `@testable import M` reach the files of target
  M that declare a name the file uses, and files of one module reach each
  other by the names they declare, so the pack, `rco replay` and `rco
  metrics measure` see Swift files and their importers; `rco affected`
  treats `Package.swift`, `Package.resolved`, `*.podspec` and the like as
  build files and `*Tests.swift` or `Tests/` files as tests. The replay on
  Alamofire/Alamofire (66% median saving, 0 losses over 100 commits) is in
  `docs/baseline/lang-swift.md` (card 1367)
- CSS: top-level selectors and at-rules (`@media`, `@keyframes`, `@import`
  and the like) and `:root` custom properties in the Tree, one line each,
  and edges from `@import` and `url()` of another stylesheet relative to
  the file, so the pack, `rco replay` and `rco metrics measure` see `.css`
  files and the stylesheets they import. A hand-written scanner, no new
  dependency. `rco affected` now reads a changed `.css` file as code: it
  selects the tests that reach it by imports or name its file, where a
  stylesheet no code file named used to select every test. The replay
  (0 losses; 36.7% median saving CSS only on mozilla/pdf.js `web/*.css`,
  0.0% on the-mill Wall stylesheets, which import nothing) is in
  `docs/baseline/lang-css.md` (card 1369)
- `rco affected`: an infra file under `test_data/` or `__tests__/` is test
  data too (as under `fixtures/`, `testdata/` and `golden/`) (#118, card 1365)
- `rco affected`: a changed build file selects every test for each language
  (`*.csproj`, `*.sln`, `*.props`, `build.gradle(.kts)`, `pom.xml` and the
  like), even when a source file only names it; a test walks every language
  in `LANG_OF` so a new one has to list its build files (#116, card 1363)
- Nodes carry an optional `module` (the path as a dotted name, or a first
  comment line `module: name`). `rco map --search` and `--get` also match
  that field, and the node objects include `line_begin` / `line_end`
  (card 1392)
- `rco map --list [KIND|PATH]`, `--search REGEX` and `--get NAME` look
  nodes up in the map and print a JSON list of the node objects as they
  are in its Trees, walking `trees[].nodes[]` and their children. `--get`
  is always a list, because names collide. `map-lookup.py`,
  `map-lookup.ps1` and `map-lookup.sh` (jq) in docs/guide/examples do the
  same three on the JSON with no rco code. The agent block says the map is
  JSON to look up, not text to grep (card 1391)
- `rco map --for` holds `parts`, one per `--for` file: its nodes (never the
  body) and, against a base (HEAD for a working-tree map, the parent in
  replay), which nodes `changed` or were `removed`. The skip note keeps the
  parts and now says to look them up. `--list`, `--search`, `--get` and the
  map-lookup scripts walk `parts` too. The agent block says not to read a
  source file top to bottom (card 1390)
- JSON is the default output of every command, not only `rco map`;
  `--format markdown` renders the same report. `rco affected --list` still
  prints one test path per line, and exit codes do not change. The
  `rco init` CI job asks for markdown where it writes the job summary
  (card 1394)
- No older shapes are read: a map JSON (`rco.agentmap/1`) without
  `notes`, `built`, `calls` or `parts`, or a part without each of its keys,
  is an error, not a default. `--list`, `--search`, `--get` and the
  map-lookup scripts need `trees` and `parts` (cards 1388, 1390, 1391)
- The map counters are named for the map: `map_tokens` and `map_skipped`
  on the events line and in rco-metrics.json, `map_events` in
  `rco metrics bypass`. The old `pack_*` names are gone, with no alias
  (card 1388 follow-up)

### fixed

- `rco tests`: a selected test file that no test function reached (a
  changed class attribute, a module-level `pytestmark`) runs whole. It is
  in `nodes` and `whole` and in `--list`, which is never empty when
  `select` is "tests", so a job that runs `pytest $(rco tests --list)`
  cannot pass on zero tests.
- `rco map` after `rco map --preload` reads the module edges from the store
  instead of parsing every file's imports again, which was most of a map built
  from the store. `--preload` stores them (and a map that fills the store
  lazily does too). On this repo at `30d1562`, `rco map --search build_map`
  with a fresh facts cache went from about 2.0 s to 0.45 s after `--preload`
  (card 1416)
- `rco merge-check --order` takes each branch's changes from its merge-base
  with `--onto` (default: the default branch), not from each pair's
  merge-base, so target commits between two cut points no longer make a
  false cycle; a pair's text verdict is `git merge-tree`'s conflicted files
  (`conflicts`), and a file both changed in different places stays listed
  under `overlap` without failing the pair (card 1406)
- The wheel smoke treats `rco pin`, `rco drift`, `rco check` and `rco contract`
  as usage errors. The events ledger probes `map` and `diff` instead of
  `pack` and `check` (card 1398)
- `config_tamper` fails only when the head config hides a hidden-code
  finding. A watched-file touch is still printed, but it is not a
  failure on its own, so a legitimate edit of `ci.yml` or
  `test-select.toml` can be green (PRs 136, 156, 161)

- `rco pack --for` no longer skips or over-trims the outline at a small
  budget: when half the imported tokens is under 128, it packs at the
  minimum budget of 128 instead of a one-line no-op, owner Forest lines
  are cut before imported signatures, and a tight budget cuts the last
  descendant of a tree node rather than the whole node, so the closest
  signatures still fit (card 1384)
- `rco merge-check --onto` decides text conflicts with `git merge-tree
  --write-tree`: a file both sides changed in different places no longer
  fails the check, each branch lists the `conflicts` git reports, and the
  output carries conflicted files and uses only, with a count in place of
  the contract change lists (#148 onto release: 557 bytes, was 106,748)
  (card 1407)
- `rco pack --for` follows same-folder imports: an absolute import of a
  sibling file (a script-style `import helper` beside the importer, or
  `import sibling` inside a package) is outlined the same way a dotted
  package import is (card 1385)
- `rco live --help-text "CMD=FILE"` reads the flags of every map node named
  CMD, so a command named in a dispatch table and defined in a Command
  class (flags from `add_arguments` and the base class) no longer reports
  each real flag as missing; `rco map` against a fresh `rco map --help`
  reports nothing (card 1408)
- `rco pack` on the current HEAD includes uncommitted working-tree edits
  (tracked changes plus untracked files that are not ignored) via a
  worktree snapshot, so a mid-change pack outlines the code the agent is
  editing; a pack of an older SHA is unchanged. Prose from the store is
  still attached for unchanged modules (card 1382)
- `rco map --list`, `--search` and `--get` say where each node is: a
  result carries its file as `path` (a nested node takes its nearest
  ancestor's) next to `line_begin` / `line_end`, so an agent opens it with
  no grep; the map itself is unchanged, and the example scripts return the
  same lists (card 1409)

- `tools/concept_train.py train --apply-drops` reads
  `drop_decisions` from the run, so it no longer raises
  `NameError` and can update taxonomy.json (card 1376)
- `rco map` fills the store lazily: when a store exists and lacks a
  commit's Trees, a plain read saves them and then the sha index, never a
  pointer, and never creates a store. `rco map --preload [COMMIT] [--name]`
  does the work of `rco update`, and `rco map --clear [--name]` empties the
  store in one transaction. The index write and the pointer swap each check,
  in the same transaction, that every Tree they name is stored, so a clear
  racing a preload or a fill no longer leaves a pointer or index naming
  deleted Trees, and a preload of an already published commit rebuilds lost
  Trees (SPIN cells code019 P11, clear_on_019 P2 and P12; card 1403)
- Python `importlib.import_module` calls that pass the module as
  `name=` or `package=` are resolved as imports (card 1380)

### changed

- `rco merge-check` JSON is `rco.merge-check/2`: its parts are `onto`
  (`rco.merge-check.onto/1`) and `uses` (`rco.merge-check.uses/1`, was the
  `notice` key with `rco.notice/2`), and `--order` is `rco.merge-check.order/1`
  (was `rco.plan/1`). `onto.clean` is the one verdict per branch; the `uses`
  part has `uses_changes` in place of a second `clean` that could say true
  next to `onto.clean: false` for the same branch (card 1417)
- `rco metrics` and every subcommand (`measure`, `summary`, `bypass`,
  `check`) are usage errors, with no aliases. `rco init --metrics` still
  writes `rco-metrics.json` from `rco baseline --pr` and uploads the
  artifact; it no longer calls `metrics check`. `src/rco/measure/bypass.py`
  and `metrics.check_file` are gone. The library in `rco.measure.metrics`
  (write, summarize, `check` of a document) stays, as do the events log
  writer and `rco baseline` (card 1399)
- `rco init` writes only current command names. The pull-request job runs
  `rco diff`, `rco tests` and `rco merge-check` against the other open PRs
  into the same base (listed with `gh api --paginate`, fetched as
  `pr/N`; a failed listing or fetch exits 3, no other PR writes a note);
  the cross-PR notice step is gone from the written workflow. The
  `--metrics` step runs `rco baseline --pr` only. A test runs init with
  each flag and checks every `rco <command>` it wrote against the cli
  registry (card 1401)
- `rco affected` is renamed `rco tests`, with the same flags and behavior;
  `rco affected` is a usage error naming `rco tests`, with no alias. The
  JSON report schema follows the command: `rco.tests/1` (was
  `rco.affected/1`). The rco.toml section is `[tests]`; an old `[affected]`
  section still reads, with a warning on stderr, and setting both is a
  usage error. `rco init` writes `rco tests` and `# [tests]`. The module
  stays `rco.ci.affected` (card 1400)
- `rco live` is renamed `rco verify`, with the same flags and behavior;
  `rco live` is a usage error naming `rco verify`, with no alias. The JSON
  report schema follows the command: `rco.verify/1` (was `rco.live/1`). The
  module stays `rco.ci.live` (card 1402)
- `rco update` is a usage error naming `rco map --preload`, which does the
  same work. `rco init` writes `rco map --preload` in the post-merge hook,
  the push job and the Cursor install line; this repo's update_store job,
  the agent block, the cloud-agents guide and the Validator README checks
  use it too. `rco init --hooks` rewrites the `rco update` run line in a
  post-merge hook an older `rco init` wrote (found by its marker); a hook
  rco did not write is never changed (card 1403)
- `rco pin`, `rco drift`, `rco check` and `rco contract` are usage errors,
  with no aliases. `rco diff` is unchanged. `src/rco/ci/pin.py`, the
  `check` command, the `pins/` folder and `docs/design/pin-contract.md`
  are gone. `rco init` no longer runs a drift step. The planted-drift
  self-test stays in `rco.ci.check`, which `rco live` and the forest
  still use for findings (card 1398)

- README rewritten as a product page: what rco saves and where it costs
  more, a 30-second start, a command table, a languages summary and how
  rco is built. The spec sections moved, text unchanged apart from heading
  levels and links, to `docs/design/`; the per-command sections to
  `docs/commands.md`. New `docs/support-matrix.md`, `docs/architecture.md`
  (with a layer diagram) and `docs/baseline/main-8730f35-compare.md`.
  Every figure names the rco git sha it was measured at: pack figures at
  `8730f35`, which has 13 commits where rco cost more than reading the
  files (same-folder imports, card 1385); language figures at the sha
  each was measured at. `docs/baseline/v0.1.8-compare.md` stays as the
  previous comparison. The README agent section matches `AGENT_BLOCK`.
  `tests/test_readme.py` caps the README at 150 lines, checks that every
  `rco` command it names exists, and checks the links in these docs;
  `tests/test_architecture.py` checks the architecture page against the
  CLI and the source tree. The README ledger (`verify/validator`) now
  finds its quotes in the moved docs too.
- pack caches the import graph, call index, refs and token counts in the
  same user-cache store as per-file extract facts, keyed on the content
  of their inputs and a version (card 1373 step 3). a cold fill of the
  store uses one sqlite transaction, not one commit per file, and takes
  the write lock only to write what the run computed, at its end, so a
  second rco on the same store does not wait for the first; a write lock
  not granted in time means the run goes on without the cache. leftover
  uncached files are parsed by a coordinator; worker count follows how
  many files are not yet stored, and drops to none when the store is
  warm. `RCO_WORKERS` sets 1, 4 or 8 workers (0 or 1 means in-process);
  a value that is not a whole number is a usage error (exit 2).
  pack and replay stay byte-identical at 1, 4 and 8 workers.

- per-file extract facts are cached in a SQLite file in the user cache
  directory, keyed on blob sha, path and extractor versions (card 1373
  step 2). `build_map` (and so pack, tree, check, update and the other
  build users) reads a hit and writes back what it computed. The
  per-checkout pointer, sha index and events log stay in `.rco/`. New
  cache directories are created 0700. When the facts file cannot be
  created, opened or written (read-only home, a cache path that is a
  file, a corrupt file), the command notes it on stderr and runs without
  it, with the same output and exit code.

- `rco pack` (card 1373 step 1): `ls-tree` and `cat-file` results are cached
  per run inside `memo.scope()`, so a pack reads each tree and blob once;
  `rco pack` opens a scope, and `rco replay` already had one. The budget cut
  still picks the same nodes as remasuring after every drop (binary search
  on the cut count, then the same hop put-back); pack and replay output stay
  byte-identical.

- Source layout, step 1 of 3 (card 1372): each language besides Python and
  SQL is a package under `rco/lang/<language>/` (its extractor, its import edge rule
  and a `LANGUAGE` spec with its test-file, build-file, call and reference
  rules) on the shared scanner `rco/lang/engine.py`. `rco/registry.py` picks
  a language's algorithms by repo type and language, so `rco.core.edges`,
  `rco.ci.affected`, `rco.core.refs`, `rco.render` and the call graph look a
  language's rules up instead of an if/elif over language ids; every repo
  has the one type "any" today. The
  tests mirror the layout under `tests/lang/`, and
  `tests/test_layout_mirror.py` checks every module there has its test file.
  Output is byte-identical: the replay on three repos and every file's edges
  and Tree on nine repos match the previous main (#119, card 1372)
- Source layout, step 2 of 3 (card 1372): the flat modules move into three
  packages. `rco/core/` holds the models, build, forest, pack, diff, refs,
  edges, update and their helpers; `rco/measure/` holds replay, metrics,
  meter, bypass and the events log; `rco/ci/` holds affected, check,
  triage, pin, plan and live. `python -m rco`, the `rco` command and
  `python -m rco.notice_report` keep their names. The tests mirror the
  packages under `tests/core/`, `tests/measure/` and `tests/ci/`, and
  `tests/test_layout_mirror.py` now covers all four packages. The pins of
  the frozen model and output contract are re-taken at their new paths.
  Output is byte-identical on the same replay and per-file checks as step 1
  (#120, card 1372)
- `rco pack` is renamed `rco map`, with no alias: `rco pack` and `rco
  outline` are usage errors. `rco map` prints JSON by default (schema
  `rco.agentmap/1`); `--format markdown` renders the same object. Without
  `--for`, the map holds every Tree at the commit as stored. The token
  budget is gone: no `--budget` on map, `rco replay` or `rco metrics
  measure`, no cuts, no hop or trimmed lines, no budget header or footer,
  and no `budget`, `pack_budget` or `pack_overrun` fields. `used`, replay
  and `rco metrics measure` count the JSON the map emits, not markdown;
  `rco metrics measure --pack FILE` is now `--map FILE` and reads that
  JSON. The `rco init` agent block and the `--metrics` job say `rco map`.
  Numbers measured earlier with a 12000 budget stay as measured (card 1388)
- Source layout, step 3 of 3 (card 1372): each command is a `Spec` in
  `rco/commands/` (its name, help, its own arguments and its run, side by
  side); `rco/cli.py` only parses and routes through one `ROUTES` table.
  The commands with logic of their own have a file each (pack, check, tree,
  update, metrics measure) and the rest are in `commands/reports.py`.
  `tests/test_commands_cap.py` caps the logic a run may hold, async
  functions included.
  Python is a registry language under `rco/lang/python/` (its extractors,
  import edges, test rule, build files and entry points) and the SQL
  extractor moves to `rco/lang/sql/`; `rco/extract.py` lists every
  extractor. No module outside `rco/lang/`, `rco/registry.py` and
  `rco/extract.py` names a language id or suffix or imports a language
  package (relative imports and importlib strings too), and
  `tests/test_no_language_branches.py` checks it, with each exemption pinned
  to a count. The layout
  check now requires `test_<name>.py` itself and lists every entry under
  `src/rco`. The sdist ships every test package. Output is byte-identical
  on the same replay and per-file checks, with Python's import edges
  compared too (card 1372)
- Sharing pass after the 1372 layout (cards 1378, 1379, 1380, 1381):
  language specs fold into one table in `rco/registry.py` as a base
  spec with per-language overrides, and `is_test` is patterns;
  `extract.py` and `edges.py` stay in each language folder. Shared
  path and package import resolvers take separators and roots as
  data. Commands share a `Command` base and a `ReportCommand` middle
  class for `--repo`, `--format` and `--out`. Specs are read-only,
  with no module-level mutable state. Help text stays byte-identical.
  Output is byte-identical on the same replay and per-file checks as
  the 1372 layout steps (cards 1378-1381)

### process and docs

- `docs/github-setup.md` is an adopter how-to for four optional CI
  patterns: pin rco 0.1.9 or later, wire `rco tests` into pytest (with
  the full-suite fallback), skip jobs by path so required checks
  report skipped, run slow whole-repo checks once per fold into main,
  and arm auto-merge only when the target ruleset requires the
  always-running checks. Each section says when it applies. This
  repository is the example; the text links to the workflow files
  rather than copying them

- CI path-selects jobs and runs pytest on the nodes `rco tests` selects.
  SPIN and the README ledger run only on a fold of a `release/**` branch
  into main, or on `workflow_dispatch` (#179)
- ci_gate judges the newest run of each workflow, not a run a body edit
  cancelled, and does not wait for pr_text on merge_group (#180, #191)

## 0.1.8 - 2026-11-27

`rco pack --for` now outlines only the files those paths import, caps
its budget at half their size, and counts tokens with tiktoken
`o200k_base` when the `tokens` extra is installed. Replay and metrics
count the pack plus the changed files on the with-rco side, and
importers of a changed public signature on the without-rco side.
Trees, Forests and packs stay deterministic: no LLM runs, and the
same commit gives the same output.

### added

- a labelled set and no-ML baseline for the 54 v1 concepts, in
  `docs/baseline/concepts/` (#98, card 1338)
- a root `.gitattributes` pins LF checkout, so a checkout on any OS keeps LF bytes in fixtures and goldens (#71, card 1220)
- concept taxonomy v2.0.0: a documented superset of the 54 v1 concepts,
  with `status` (`trained`, `untrained`, or `dropped`), optional
  aliases, and a record that stays in the file when a concept is later
  dropped. A check fails if a v1 id is deleted instead of marked
  dropped. Labels and the baseline run stay on taxonomy 1.0.0; nothing
  was relabelled (#107, card 1352)

### fixed

- `rco pack --for` no longer crashes when a JS or TS file imports an in-repo JSON file such as package.json (#104, card 1349)
- `rco pack --for` and replay resolve go, rust and js workspace imports through go.mod, Cargo.toml and package.json (#105, card 1350)
- the events log records `for_cut` when the `--for` list is cut to fit the
  line, notes a short write on stderr without changing the exit, logs
  `--for` paths as repo paths, and writes a line with `cmd` null for a
  usage error (#108, card 1348)
- identifier findings in the commit range or PR text now fail CI, via `.github/workflows/hygiene_gate.yml` (the report-only job in ci.yml is unchanged; #106, card 1353)

### changed

- the without-rco side of `rco metrics measure` and `rco replay` also counts
  the files that import a changed file whose public signature changed. The
  files counted are defined once, in `rco.meter.read_set`. The pack itself
  does not yet add importer call sites; that is card 1360 (#113, card 1359)
- `rco metrics measure` counts the pack plus the changed files on the with-rco side, the same definition as `rco replay`. A skipped pack is a tie. A `rco pack` run records `pack_tokens`, `pack_budget`, `pack_skipped` and `pack_overrun` on the events line; when `.rco/` is missing, those fields are one note on stderr and the tree is not written. A recompute of 47 the-mill artifacts is in `docs/baseline/pipeline-meter-47.md` (#112, card 1351)
- `rco init --agents` reports the marked `AGENTS.md` block's size in tokens, using the same estimate as `rco pack` (#111, card 1356)
- `rco init --agents` tells the agent that after a compaction it should rerun `rco pack --for FILE...` instead of rereading the files (#110, card 1355)
- with `--for`, a one-hop module is a Forest line or a hop line, not both:
  a hop line is put back only after its Forest line was cut (#109, card 1347)
- `rco pack` counts its budget in tiktoken `o200k_base` tokens when the
  `tokens` extra is installed, otherwise characters / 3.5, rounded up, so
  signature-dense packs stay within `--budget`. After every content cut,
  a pack that is still over budget shortens the trimmed footer to counts
  and, if only the header and footer remain, names that residue in a note
  (#102, card 1343)
- `rco replay` counts each changed file once (the pack no longer outlines
  them), sends nothing when the pack skips (a tie), and renders each pack's
  header as if the commit were HEAD with a clean working tree, so replay no
  longer adds a "files differ" warning no agent would see. `--format json`
  adds per-commit changed and imported tokens, imported files, pack tokens,
  `pack_skipped` and signature `coverage`; `--since DATE` replays every code
  commit since a date. Per-file work is cached for the run (#101, card 1344)
- the `rco pack` line in `rco --help` describes the --for pack (#101, card 1344)
- `rco pack --for` outlines the files the `--for` files import (one hop in
  the file import graph, across module boundaries) instead of every file of
  the owning modules, and leaves out the `--for` files' own outlines, which
  the agent opens anyway. Imported files are ranked nearest first and budget
  cuts remove the farthest file first, not the last nodes in path order
  (#97, card 1340)
- `rco pack --for` treats `--budget` as a cap, not a target: the budget is
  the smaller of `--budget` and half the estimated tokens of the imported
  files. When the `--for` files import no other file in the repo, or that
  budget is under 128, the pack is one `nothing to add` line and exits 0
  (#99, card 1341)
- `rco pack --for` shows only the Forest lines of the owning modules and
  their one-hop modules, not the whole-repo Forest, and cuts those neighbor
  lines before any Tree node; the owners' lines go last. Without `--for`
  the full Forest stays (#100, card 1342)
- README layer 3 drops a stale events-table line and says a pack ran, not that it was read (#103)

## 0.1.7 - 2026-11-27

`rco pack` now says how fresh it is, every run leaves a line in an events
log, and a repo can point its agents at the pack with `rco init --agents`.
Trees, Forests and packs stay deterministic: no LLM runs, and the same
commit gives the same output. The smallest `--budget` rises from 64 to 128.

### added

- every rco run appends one JSON line (run id, UTC start, command, exit
  code, store pointer, HEAD, duration, and for `rco pack` the `--for` paths)
  to `.rco/events.jsonl`, but only once `.rco/` exists, so read-only commands
  in a fresh clone still write nothing. One `O_APPEND` write of at most
  4096 bytes per run keeps concurrent runs whole on a local disk; a log
  failure never changes the exit code (README, Events log) (#86, card 1314)
- `rco init --agents` writes one marked block at the top of `AGENTS.md`
  (created if missing) and of `CLAUDE.md` (as `@AGENTS.md`), `GEMINI.md`
  and `.github/copilot-instructions.md` when they exist, telling an agent
  to run `rco pack --for FILE...` before reading code. A second run changes
  nothing; rco edits only between its markers and keeps line endings, a
  leading BOM and the file mode, and it writes through a symlinked
  `CLAUDE.md` or `AGENTS.md` instead of replacing the link. A file that is
  not UTF-8 is left alone with a message.
  Files over 16 KiB get a size warning. It also writes
  `.cursor/environment.json` when `.cursor/` exists and the file does not,
  and reports the `read: [AGENTS.md]` line to add to `.aider.conf.yml`.
  Opt-in; plain `rco init` is unchanged (#88, card 1316)
- `rco replay` estimates what rco saves on your own repo in one command: it
  replays the last N code commits and prints tokens and file reads with
  rco (the pack plus the changed files) and without (the changed files and
  their imports, one hop), the medians, and its method and limits. It says
  plainly when rco does not win. No agent, store or file edit; an estimate,
  not an agent measurement. `pip install "repo-context-optimizer[tokens]"`
  adds tiktoken for real token counts; without it the counts are labelled
  chars/4 estimates (#89, card 1319). With `.rco/` present it appends its one
  events line, like every run; it edits no file
- `rco pack` says where it came from on its second line: the commit, the
  source (store or git), HEAD, how many commits behind HEAD, and whether
  the working tree differs. With `--for`, a warning line names the changed
  files in those modules (up to 10). Both lines are never cut, and the
  command still exits 0. `--format json` adds a `built` key; the schema
  stays `rco.pack/1` and its reader accepts packs with or without `built`
  (#87, card 1315)
- docs: `docs/guide/cloud-agents.md` (what to commit and the setup hook per
  platform; its measured benefit says "unmeasured"), the examples
  `docs/guide/examples/AGENTS.rco.md` and `cursor-environment.json`, and
  `docs/baseline/cloud-ab.md` (the Bot-then-Build measurement method and an
  empty results table) (#92, card 1313)
- `rco metrics measure` writes a schema-1 `rco-metrics.json` for one pull
  request (bytes and tokens without rco versus the pack); `rco metrics check`
  exits 1 if that file is missing or incomplete
- `rco metrics bypass` reports code commits that no `rco pack` run preceded,
  from `.rco/events.jsonl` and git history: a pack run covers a commit when it
  exited 0 or 1 at the commit's parent (or an ancestor) and finished no later
  than the commit and at most `--window-min` minutes before it. Counts and
  ids only, byte-identical for the same inputs; exit 0, or 1 with `--strict`
  when any commit is uncovered; a missing or empty events file is exit 2. It
  shows a pack ran, not that it was read (#91, card 1317)
- `rco metrics summary` rolls many of those files into a trend: count, mean
  and median ratio, total bytes and tokens saved, and the best and worst PRs,
  in text or `--json` (#81, card 1301)
- `rco init --metrics` is an opt-in that packs changed files, writes
  `rco-metrics.json`, and uploads the `rco-report` artifact; default `rco init`
  is unchanged (#81)
- `tools/fetch_rco_metrics.py` downloads recent `rco-report` artifacts with
  the GitHub CLI already authenticated in the environment
- `rco affected` maps a changed file to the tests that run or read it by
  path: a code file that names the file counts as a reader (the planted
  `ci/notice_report.sh` miss from the 0.1.4 audit)
- `rco affected --format json` adds `select` (`all`, `tests` or `none`),
  `by_path` and `docs`, so a CI job can skip tests on a docs-only change
  (#80, card 1235 step 1)

### fixed

- `rco update` killed after the pointer swap and before the prose queue no
  longer leaves the store stale for good: the queue is derived from
  staleness (every module of the published SHA with no prose for its
  TreeHash), also when the rerun finds the SHA already published.
  `tests/test_update_process.py` runs the real CLI twice, kills it at each
  step and reruns it, and races three updates; SPIN property 8 models the
  kill (#90, card 1318)

### changed

- the smallest `rco pack --budget` is 128 estimated tokens, up from 64, so
  the header, the new freshness line and a short warning still fit (#87)
- the default `rco pack --budget` is 12000 estimated tokens, raised from
  8000 so current packs fit with headroom (Phase 0 sizes). A pack that is
  still over its budget after every cut is a warning on stderr, in the
  pack notes, and as `pack_overrun` in `rco-metrics.json`; the command
  exits 0 (exit 1 still means stale prose). `rco metrics measure` writes
  the budget-used line to the GitHub job summary and a workflow warning
  on overrun, so the `rco init --metrics` workflow stays valid YAML and
  does not fail the job (#83)
- `rco affected`: docs no code file names select nothing instead of
  setting `run_all`; test config and infra (`pyproject.toml`, a top-level
  `conftest.py`, lock files, CI workflows, ...) set `run_all` even when
  they are code (#80, card 1235 step 1)

### process and docs

- CI calls the shared `si4ai/.github` `pr_text` and `hygiene` workflows,
  pinned to a commit, instead of its own copies (#93, #94)
- docs: `docs/research/agent-platforms.md`, a public-docs snapshot of agent
  instruction files and pre-warm hooks (#85); the README's third
  verification layer is rewritten around protocol conformance (#84);
  `docs/github-setup.md` and the adopting guide
  are refreshed for 0.1.6 (#73, #76); the README says `--for` is optional (#74)
- `readme_ledger` R20 compares the test-select jobs to the select outputs (#75)
- CI: a diff and affected report on pull requests and a store update on push
  (#77, card 1228); Dependabot for pip and GitHub Actions (#79, #82);
  `__pycache__/` and `.rco/` are in `.gitignore` (#78)

## 0.1.6 - 2026-11-20

Setup for a new repository is `rco init` alone. Trees, Forests, and
packs stay deterministic: no LLM runs, and the same commit gives the
same output.

### added

- the cross-PR notice ships in the wheel as `python -m rco.notice_report`
  (with its lister, `rco.notice_heads`), so a repository no longer copies
  `ci/notice_report.sh` and `ci/notice_heads.py`; the wheel smoke test runs
  it from an install with no rco repo tree
- the `rco init` workflow runs that notice on pull requests and asks for
  `pull-requests: read`; it still fails only on exit 2 or 3

### changed

- this repo's `notice_report` CI job runs `python -m rco.notice_report`
  from the tree under test; `ci/notice_report.sh` and `ci/notice_heads.py`
  are gone
- `docs/guide/adopting-rco.md` is rewritten for 0.1.6: setup is
  `rco init`, the local store is per checkout, and the 0.1.1 measurements
  and fixed known issues are removed

## 0.1.5 - 2026-11-19

Fixes from a Windows test run. Trees, Forests, and packs stay
deterministic: no LLM runs, and the same commit gives the same output.

### fixed

- CRLF shell and PowerShell files keep their `source` and dot-source
  import edges; CR now ends a shell word (card 1217, #65)
- `--for` paths with backslashes resolve to the same module as
  forward-slash paths in `tree`, `pack`, and `pin`; pins still store
  POSIX paths (card 1218, #66)
- `tools/phase0_baseline.py` imports and extracts where the POSIX-only
  `resource` module is missing; `process_max_rss_mb` is null there
  (card 1219, #67)
- the test suite no longer needs `python3` or `sh` on PATH: it runs the
  dist checker with the current interpreter and skips only the hook run
  when `sh` is absent (card 1221, #68)
- reserved backend names are documented and guarded: a reserved name is
  refused before any `rco.backends` entry point loads, and a test fails
  if a reserved name is registered as an entry point (card 1222, #69)

## 0.1.4 - 2026-11-13

A fix from the 0.1.3 validator recheck. Trees, Forests, and packs stay
deterministic: no LLM runs, and the same commit gives the same output.

### fixed

- usage errors that start with `rco.toml:` print with the `rco: ` prefix
  again (`rco: rco.toml: ...`); only argparse errors, which already name
  `rco` or `rco COMMAND`, skip it (#63)

## 0.1.3 - 2026-11-13

Fixes from the 0.1.2 validator warnings and the post-ship cold test.
Trees, Forests, and packs stay deterministic: no LLM runs, and the same
commit gives the same output.

### added

- tests that fail if a union-with-none annotation stops resolving, if a
  constructor assignment loses its type, if `rco plan` counts an
  added-only symbol as a use, or if a stacked branch is not ordered
  after its base (#53)

### changed

- `rco plan` compares each pair against that pair's own merge-base,
  unless `--base` is given (#56)
- `rco notice` lists this PR's contract changes once, then per-branch
  overlap and impacted files, in neutral wording (#57)
- `rco notice --format json` is now `rco.notice/2`: top-level `head` and
  `base` replace `target`, and the contract change list sits at the top
  level, not on each branch (#62)
- `rco pack` puts hop lines back when later cuts leave room for them,
  and lists test modules after non-test modules (#54)
- a repository with no commits yields an empty pack, tree, and forest
  with exit 0 (#58)
- a `--for` path that matches no module warns on stderr, keeps exit 0,
  and leaves stdout unchanged (#58)

### fixed

- `rco notice` with no branch no longer says triage needs a BRANCH
  (#57, #58)
- a missing BRANCH on triage, notice, or plan names that command in the
  usage error (#62)
- progress from triage, notice, and plan is labelled with that command,
  not `rco diff` (#55, #56, #57)
- singular forms for one changed file and one change (#55)
- `--help` documents sha, base, head, and pack `--for`, and shows
  plan, triage, and notice branches as required (#58)
- README: the "never invents a caller" claim is scoped to Python;
  usage for tree, forest, and check; MAP is `rco tree --format json`;
  absolute links for the PyPI page; stale install and status lines (#59)


## 0.1.2 - 2026-11-13

0.1.1 was merged to main but never tagged or published to PyPI. 0.1.2 is the first
install after 0.1.0, so it carries everything in the 0.1.1 entry below
as well as the changes here. Everything stays deterministic: no LLM runs,
and the same commit gives the same Trees, Forest, and pack bytes.

Trees change for repos with JavaScript/TypeScript, Go, Rust, shell, or
PowerShell files, and every ModuleHash changes because the extractor
list is part of it. A store from 0.1.x re-extracts once on the first
`rco update`. Module ids change only in repos with an `rco.toml`
`[[module]]` rule, a `package.json`, or a `Cargo.toml` with `[package]`.

### added

- bundled parsers for JavaScript/TypeScript, Go, Rust, shell, and
  PowerShell (new Kind `srcmodule`), with no new dependency. Public
  symbols, signatures, the first doc comment line, and exports (#40).
- derived prose: a module line from the names its Tree defines, and in
  a pack, a line for each undocumented class or function from its name,
  signature, in-repo calls, and callers (resolved through imports).
  Marked `derived`, and it passes the name-in-Tree check (#41).
- modules from an `rco.toml` override file (`[[module]]` id plus path
  globs, first match wins), then `package.json` and `Cargo.toml`
  manifests, then directories. Read from git at each SHA (#42).
- import edges for JavaScript/TypeScript, Go, Rust, shell, and
  PowerShell in the Forest and in `rco check` (#42).
- `rco affected`: tests that reach a changed file through in-repo
  imports, at both BASE and HEAD. A changed non-code file sets
  `run_all` with the reason. `--ignore`, `--list` (#43).
- `rco diff --staged` and `--worktree` (also on `rco affected`): the
  index or working tree becomes a commit object with fixed metadata.
  The real index is never touched (#43).
- `rco.toml` settings: `backend` (`sqlite` or an `rco.backends` entry
  point adapter), `[store] path`, `[affected] ignore`. The store
  conformance suite ships as `rco.store.conformance` (#44).
- a recipe for a store cached across CI runs (#44).
- `rco init`: writes `rco.toml` (all commented out) and a CI report
  workflow, and with `--hooks` a post-merge hook that runs `rco update`.
  It never overwrites a file (#45).
- `rco live`: checks the map against a captured SQL schema dump,
  OpenAPI or Swagger JSON, and `--help` texts. rco never runs repo code
  (#46).
- `rco plan BRANCH BRANCH... [--base BASE]`: simple merge planning.
  Against the branches' common merge-base, for each pair: files both
  changed, uses of symbols one branch changed or removed in the other's
  changed files, module dependencies in the Forest, tests that see both
  sides, stacking, and a merge order. Every report lists what it cannot
  prove. Read-only (#51).

### changed

- `rco diff` callers are resolved to the changed symbol's file and
  qualname (imports, module aliases, `self`, annotated and returned
  types, Go `pkg.Name`), not matched by bare name, in Python and every
  bundled language. On a large repo the caller count for 20 commits fell
  from 10,106 to 613 (#49).
- `rco triage` and `rco notice` use the same index, so changed JS/TS,
  Go, Rust, shell, and PowerShell files count as impacted (#50).

### fixed

- the `notice_report` CI job diffs from the merge-base of the PR base
  tip and head, not the base tip, and compares only open PRs into the
  same base branch (#39).
- `rco pack` and `rco check` now find the store from a subdirectory of
  the working tree (#44).
- the CI drift report job no longer fails on drift; drift is a
  warning, and only a usage error or crash fails it (#40).

### not shipped

LLM prose (off by design), the mill backend extra, mail notices
through a backend, `tw rco update` runs, the MCP backend, and merge
planning beyond `rco plan`. Naming `mill` or `mcp` as the backend is a usage error.

## 0.1.1 - 2026-11-12 (not published)

Adds the phase 3 cold-agent A/B harness and phase 5 notice CI on top of
0.1.0. Pack output is unchanged from 0.1.0; only `rco --version` and the
harness's `rco_version` field change.

### added

- a cold-agent A/B harness (`tools/phase3_ab.py`) that writes control and
  treatment briefs and scores cold-test kit logs. It never launches
  agents and it refuses a token-savings claim unless every arm has a
  platform tokenizer count. The A/B that counts still waits until this
  forest release is the one under test (card 1190, #32).
- a report-only `notice_report` CI job: other open PR heads are listed as
  `pr-N` (never a desk) and `rco notice` is written to the job summary.
  A usage error or crash fails the job; a hint never does. A triage
  design note and a clean-branch baseline are recorded (card 1189, #35).

### release gate

A pass from the validator desk, then the human's GO, then the `v0.1.1`
tag, then the human approves the `pypi` environment run.

## 0.1.0 - 2026-11-12

First installable release of phase 2. Rough on purpose, so it can be
dogfooded. Python import edges only, package-grain modules, no override
file, no mill backend, no triage, and no A/B claim.

Install: `pip install repo-context-optimizer` (or pipx). That installs
the `rco` command.

### added

- trees, the map checker, and `rco diff` for Python, CLI, SQL, and routes
  (phase 1). Zero runtime dependencies and no network at runtime.
- `rco update`, `rco pack`, and `rco forest`, with a local SQLite store
  under `.rco/` (phase 2). The store is per worktree. `.rco/` is added to
  `.git/info/exclude`, never to `.gitignore`.
- mined prose on by default: `rco update` drains the queue from
  docstrings, module headers, and READMEs. The LLM path ships off.
- a name-in-tree check: names cited in prose that are not in the Tree are
  shown in the pack and counted by `rco check` when a store is present.
- `rco check` accepts an `rco.forest/1` file and reports `edge` findings
  against the same Forest graph `rco forest` shows.
- `rco pack` cuts empty Forest lines (layer 0, no edges, nothing owned, no
  prose) before Tree nodes, from the deepest level up, and keeps a parent
  line until all of its children are cut.
- history replay: incremental `rco update` equals a full rebuild at every
  SHA of a fixture history and of this repository.
- zero-config acceptance smokes for a small Python repo, a polyglot repo,
  a large layout, submodules, LFS pointer files, and an empty repo.
- release workflow (`.github/workflows/release.yml`): a `v*` tag builds
  the sdist and wheel, runs tests, `twine check`, dist checks, and a
  wheel smoke, then publishes to PyPI with trusted publishing (OIDC, no
  token) in the `pypi` environment. A workflow dispatch publishes the
  same artifacts to test.pypi.org in the `testpypi` environment, as the
  rehearsal before a tag.

### release gate

A pass from the validator desk, then the human's GO on the SHA, then the
`v0.1.0` tag, then the human approves the `pypi` environment run.
