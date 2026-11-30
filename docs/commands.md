# Commands

`rco tree`, `rco check`, `rco diff`, `rco map`, and `rco update` have landed; see [Just works](design/zero-config.md#just-works). The [output contract](design/output-contract.md#output-contract) applies to every shipped command. `rco replay` estimates the saving on your own history, `rco init --agents` points agent instruction files at the map, and `rco metrics` rolls up token-efficiency numbers from `rco-metrics.json` files and lists commits no map run preceded. `rco triage` and `rco notice` (phase 5, hints only) have landed, and so has `rco plan` (simple merge planning, a plan only). Defaults match the [quick start](design/zero-config.md#just-works).

## `rco map [SHA] [--for FILES] [--list [KIND|PATH] | --search REGEX | --get NAME]`

- Output is JSON (schema `rco.agentmap/1`), like every command's (card 1394); `--format markdown` renders the same object.
- `SHA` defaults to `HEAD`. A repository with no commits still yields an empty map and exit 0.
- `--for` is optional. If omitted, the map is the whole-repo Forest plus every Tree at the commit as stored (`trees`, the same Tree JSON `rco update` writes and `rco tree` prints). If present, the map is the Forest entries of the modules that own those paths and of their one-hop modules (depends on and used by), and the signatures of the files the `--for` files import (one hop in the file import graph, across module boundaries). The `--for` files' own nodes are in `parts`, not in `trees` (see below). Imported files are ranked nearest first (imported by more `--for` files, then nearer by directory, then by path). A `--for` path that matches no module is a warning on stderr; the command still exits 0.
- When the `--for` files import no other file in the repo and have no call sites, the map is one note, `nothing to add for these files: they import no other file in the repo; look up their parts`, plus `parts`, and exits 0.
- There is no size cap and nothing is cut. `used` is the estimated tokens of the JSON the command emits (tiktoken `o200k_base` when the `tokens` extra is installed, otherwise characters / 3.5, rounded up), measured from that JSON.
- `built` says where the map came from: `source` (`store`, `git` or `worktree`), `head`, `behind` (commits behind HEAD, or null when not on HEAD's history) and `differs` (working-tree paths that differ; with `--for`, only paths in the owning modules). With `source` `worktree`, those edits are already in the map. The command still exits 0.
- `parts` (card 1390) has one entry per `--for` file: `path`, `base`, `nodes` (the file's nodes as in its Tree: signatures, docs and children, never the body), `changed` and `removed`. With a base (HEAD for a working-tree map; replay passes the commit's parent), `changed` lists the nodes that are new or whose object (kind, name, sig, doc, attrs) differs from base, and `removed` the ones that are gone, each as its names from the file's top node down (`["pkg.a", "Job", "run"]`). With no base (a clean map), `base` and `changed` are null and the part is the outline. A body-only edit changes no node, since nodes carry no body or line range yet. The agent looks parts up instead of reading the file top to bottom, and opens the file only to edit there.
- `--list`, `--search` and `--get` look nodes up in that same map and print a JSON list (card 1391). Each item is a node object as it is in the map's Trees (`kind`, `name`, `path`, `sig`, `doc`, `attrs`, `children`), found by walking `trees[].nodes[]`, then `parts[].nodes[]`, and their `children` depth first. `--list` returns every node; `--list KIND` (a kind some node has, such as `function`, `method`, `class`, `flag`) or `--list PATH` (a file or directory; a child node belongs to its parent's file) filters it. `--search REGEX` returns the nodes whose name matches (Python `re.search`); `--get NAME` returns the nodes with exactly that name, always as a list, since names collide (`run`, `to_obj`, `--repo`). Use one of the three at a time; they combine with `--for` and `SHA`. Child nodes carry no `path` of their own. With no rco code, [`map-lookup.py`](guide/examples/map-lookup.py), [`map-lookup.ps1`](guide/examples/map-lookup.ps1) and [`map-lookup.sh`](guide/examples/map-lookup.sh) (jq) do the same three on the JSON.
- Known limit: the check runs when the map is built. A map saved to a file and read later still shows the commit and the HEAD it was built at; compare those with the current HEAD yourself.

The map is looked up; raw files are fetched on demand.

Which command reads and writes what:

```mermaid
flowchart LR
    G[git history] --> UP[rco update]
    UP -->|Trees, Forest, pointer| ST[(store)]
    ST --> PK[rco map]
    ST --> DF[rco diff]
    G --> DF
    DF -->|contract changes| TR[rco triage]
    B[open branches] --> TR
    PK --> A[agent]
    TR -->|clean or structural brief| A
```

## `rco replay [--last N] [--since DATE] [--max-files N]`

An estimate of what rco saves on this repo, from its own history. It replays the last N (default 10) non-merge commits that changed code, or with `--since DATE` every such commit since then (a bare `YYYY-MM-DD` means midnight local time; `--last` still caps the count when both are given). Each commit's diff stands in for an agent's first useful edit:

- without rco: the changed code files, plus the in-repo files they import (one hop), plus the files that import a changed file whose public signature changed. A lower bound, since real agents also search.
- with rco: the `rco map --for CHANGED` JSON plus the changed files, which the agent still opens to edit. The map outlines only the files they import, so each changed file is counted once. When the map skips (nothing worth outlining), nothing is sent and the commit is a tie: with rco equals without rco.

It reports tokens (tiktoken `o200k_base` with the `tokens` extra; otherwise characters / 4, labelled as an estimate) and file reads per commit, the medians, the percent saved, and how many commits the map cost more than the imported files it replaced. If rco does not win, the report says so. Limits it prints every time: the map is aimed at exactly the files the commit changed (a real agent must guess them), file reads stand in for tool calls, and files are read at the commit itself. The map's `built` fields read as if that commit were HEAD with a clean working tree, as an agent mapping there would see it. The map is built from git, so no `rco update` is needed and it edits no file. With `.rco/` present it appends its one line to the [events log](design/output-contract.md#events-log), like every rco run; the maps it builds inside add none. Root commits (also the oldest commit in a shallow clone) and commits that change more than `--max-files` (default 50) code files are skipped and counted. Exit 0, or 2 when no commit qualifies. `--format json` gives schema `rco.replay/1`; per commit it carries the changed and imported files and tokens (`without.imported_files`, `without.imported_tokens`, `without.importer_files`, `without.importer_tokens`, `with.changed_tokens`), `with.map_tokens`, `with.map_skipped`, and `coverage` (how many changed and imported files have signatures in the map, plus importers, call_sites and call_sites_in_pack, read from the map JSON object); the summary also has `call_site_misses` and `call_site_commits`. Per-file work (extracted signatures, import statements) is cached by file content for the run, so a replay over a month of a mid-size repo takes minutes, not most of an hour. Real agent tokens and tool calls to the first useful edit need the agent's own session log, which is a later step.

## `rco tree [SHA] [--for PATHS]`

`SHA` defaults to `HEAD`. Prints the Map (the Trees) of that commit. `--for` limits the Map to the modules that own those paths; a path that matches no module is a warning on stderr, and the command still exits 0. A repository with no commits yields an empty Map (`modules=0`) and exit 0. `--format json` writes the Map JSON that `rco check` takes as MAP.

## `rco forest [SHA]`

`SHA` defaults to `HEAD`. Prints the computed Forest of that commit. `--format json` writes the Forest JSON that `rco check` takes as FOREST. A repository with no commits yields an empty Forest and exit 0.

## `rco check MAP|FOREST [SHA] [--selftest]`

Checks a claimed map or forest against the code at a commit. MAP is the output of `rco tree --format json`. FOREST is the output of `rco forest --format json`. `SHA` defaults to the SHA recorded in that file. `--selftest` runs the planted-drift self-test and needs no file. Exit 0 if the claim matches the code, 1 on findings, 2 if no file and no `--selftest` are given.

## `rco diff [BASE] [HEAD]`

`BASE` defaults to the merge-base of the repository's default branch and `HEAD`. `HEAD` defaults to `HEAD`.

Lists added, removed, and changed signatures, flags, columns, and routes. For each changed class, function, method, field, or constant, it lists callers as `file:line`. A caller counts only when it resolves to that symbol. In Python, that means through imports, `self`, an annotation, an assignment from a constructor or from a function whose declared return type is the class, or a constructor keyword. An attribute on a receiver rco cannot resolve is not counted, so in Python rco can miss a caller but never invents one. In JS/TS, Go, Rust, shell, and PowerShell, a top-level name counts as a whole-word use in the defining file or in a file that imports it (for Go, also the same package), and a member counts as `.name` (or `::name` in Rust) on any receiver in those files; that can invent a caller, for example `cfg.timeout` in a file that imports a class with a `timeout` field.

`rco diff --staged [BASE]` diffs the index and `rco diff --worktree [BASE]` diffs the working tree (tracked changes plus untracked files that are not ignored). With either flag, `BASE` defaults to `HEAD`. rco still reads only git objects. It first writes the index or working tree as a commit object with fixed author, committer, and dates, so the same content always gives the same SHA. Only loose objects are written: no ref moves, and the real index is never touched.

## `rco affected [BASE] [HEAD]`

Selects tests from a diff. A test is picked when it changed itself or reaches a changed file through in-repo imports in any supported language. Imports are read at both `BASE` and `HEAD`, so a test that imported a deleted file is still picked. Python imports also resolve from the importing file's own directory, as pytest sees them. A changed nested `conftest.py` picks every test under its directory.

A changed file is also picked up by path: any code file whose text names its file name (a test that runs `ci/report.sh` or opens `data/cases.json`) counts as a reader, and the tests that are or import that reader are picked. This is a text match on the file name, so it can pick too many tests, never too few, for files named in full.

Docs (`*.md`, `*.rst`, `*.adoc`, `LICENSE` and the like, anything under `docs/` or `doc/`) that no code file names pick nothing, so a docs-only change needs no tests. Files under a test directory (`tests/`, `fixtures/`, `testdata/`, ...) are never docs. Test config and infra (`pyproject.toml`, `setup.cfg`, `setup.py`, `tox.ini`, `pytest.ini`, a top-level `conftest.py`, requirements and lock files, `package.json`, `go.mod`, `Cargo.toml`, `Makefile`, `rco.toml`, `.github/workflows/`, and each language's build files such as `*.csproj`, `*.sln`, `*.props`, `build.gradle(.kts)`, `settings.gradle(.kts)`, `pom.xml`, `composer.json`, even when a code file names one) sets `run_all`. An infra file under `fixtures/`, `testdata/`, `test_data/`, `golden/` or `__tests__/` is test data; one under `test/` or `tests/` is not. Any other file that is not code and that no code file names sets `run_all` too. Each reason is listed. `--ignore GLOB` drops paths that you know no test reads. `--staged` and `--worktree` work as in `rco diff`.

For CI, `--format json` gives `select`: `all` (run every test), `tests` (run the `tests` list) or `none` (skip the test job), plus `by_path` (each changed file and the code files that name it in code, not in a comment, a docstring or a fixture tree they write), `scans` (each changed file and the Python files that walk or glob its directory, such as a test that checks every module under `src/`) and `docs` (changed docs that picked nothing). `--list` prints only the test paths, one per line, and every test when `run_all` is set. With `select` of `none` the list is empty, and `pytest $(rco affected --list)` then runs everything, which is safe; to skip, read `select`. Imports computed at run time, and files opened by a computed name or a glob of a directory rco cannot resolve from `__file__`, `Path()` or `os.path`, are not seen. Test files are `test_*.py`, `*_test.py`, `*_test.go`, `*.test.*`, `*.spec.*`, anything under `__tests__/`, `.rs` files directly in a `tests/` directory, Java `*Test.java`, `*Tests.java`, `*IT.java`, `*TestCase.java`, `Test*.java` and `.java` files under `test/` or `tests/`, C# `*Test.cs`, `*Tests.cs`, `*TestCase.cs`, `*Fixture.cs` and `.cs` files under `test/`, `tests/` or a `*.Tests` project directory, Kotlin `*Test.kt`, `*Tests.kt`, `*IT.kt`, `*TestCase.kt`, `*Spec.kt` and `.kt` files under `test/`, `tests/` or a `*Test` source set such as `jvmTest/`, and PHP `*Test.php`, `*Tests.php`, `*TestCase.php` and `.php` files under `tests/` or `test/`. Always exits 0.

## `rco triage`

Triage never rebases, merges, or pushes anyone's branch. For each open branch it reports either `clean: no changed file, no changed contract used` or a structural brief, as a hint. The branch owner or a merge-main step acts on that hint.

Usage: `rco triage BRANCH... [--onto TARGET]` (at least one BRANCH; TARGET defaults to the default branch). The cross-PR contract notice is `rco notice BRANCH... [--base BASE] [--head HEAD]` (at least one other BRANCH): it lists this PR's contract changes once, then, per other branch, the files that branch changed that use one of those contracts and the files changed on both sides. The wording is a neutral hint about this PR, not an upstream structural brief. The JSON schema is `rco.notice/2`. It names branches, not desks, and always exits 0, so a CI job running it is a visible hint, never a block. In CI (`python -m rco.notice_report`, shipped in the wheel and written into the `rco init` workflow), BASE is the merge-base of the PR base tip and head, and only open PRs into the same base branch are compared. Both find callers with the same qualified index as `rco diff`, in Python, JS/TS, Go, Rust, shell, and PowerShell. CLI, SQL, and route changes show up as files changed on both sides.

An unchanged contract can still hide a behavior change, so tests still run (`rco affected` picks which). The hypothesis, to be measured in Phase 5, is that many branches are contract-clean and need no structural update.

## `rco plan BRANCH BRANCH... [--base BASE]`

Simple merge planning, deterministic and read-only: it never merges, rebases, or pushes. Each pair is compared against that pair's own merge-base, unless `--base` is given, in which case every pair uses that commit. The per-branch overview is still read against the common merge-base of all the branches (or `--base`). For each branch it reads the changed files, the contract changes (as `rco diff` reports them, without doc-only changes), the modules whose Tree changed, and the Forest of the branch head. Then, for each ordered pair (A, B), it reports what A changes that B uses:

- **files changed on both:** where a textual merge can conflict.
- **uses:** lines in B's changed files that reference a symbol whose contract A changed or removed, resolved by the same qualified index as `rco diff` (Python, JS/TS, Go, Rust, shell, PowerShell). A symbol A only added is not a use.
- **module dependencies:** a module B changed that depends, in B's Forest, on a module where A changed or removed a contract, when no use above explains it.
- **tests:** test files that reach both A's and B's changed files through in-repo imports (the `rco affected` graph at BASE, A, and B). Run them on the merged result.
- **stacked:** B already has all of A's commits.

The merge order puts B after A when B uses, depends on, or is stacked on A, layered like the Forest. A cycle is listed, and its branches share a layer. Changed files that are not code are listed per branch, because who reads them is unknown. Every report ends with what the plan cannot prove: a function body changed under an unchanged contract (only the shared tests see it), references the index does not resolve (calls across languages, dynamic dispatch, run-time imports, positional constructor arguments), and the fact that a clean pair is no proof the merged result works. Exit 1 when any pair has a finding. The JSON schema is `rco.plan/1`.

## `rco live [SHA] [--schema FILE] [--openapi FILE] [--help-text CMD=FILE]...`

Checks the map against real outputs that you captured. rco never runs repo code, so you capture what the running system says and pass in the files:

- `--schema` takes a SQL schema dump (`pg_dump --schema-only`, `sqlite3 db .schema`). Tables, views, and column names are compared; column types are not, because dumps spell them differently.
- `--openapi` takes an OpenAPI or Swagger JSON document, compared against the routes. Path parameters match in any spelling (`{id}`, `<int:id>`, `:id`), and an `ANY` route matches every method.
- `--help-text "tool run=run-help.txt"` takes a captured `tool run --help`, compared against that command's long flags.

`missing` means the live output has something the map lacks. `extra` means the map claims something the live output lacks. Exit 1 on any finding.

## `rco update`

The incremental post-merge updater described above.

## `rco init [--hooks] [--remove-hooks] [--no-config] [--no-ci] [--metrics] [--agents]`

One-step setup. It writes only files that don't exist yet, never overwrites one, and reports each file as wrote or kept:

- `rco.toml` with every setting commented out, so nothing changes until you edit it.
- `.github/workflows/rco.yml`. On a pull request, it puts `rco diff`, `rco affected`, and the cross-PR notice into the job summary. The notice step is `python -m rco.notice_report`, which ships in the wheel: it lists the other open PRs into the same base with `gh api` (the job asks for `pull-requests: read`), fetches their heads, and runs `rco notice`. On a push to the default branch, it runs `rco update` with the store cached. Actions are pinned to full SHAs. It fails only on exit 2 or 3. With `--metrics`, the pull-request job also maps the changed files (`rco map`, JSON), writes `rco-metrics.json`, and uploads the `rco-report` artifact so you can roll the numbers up later with `rco metrics summary`.
- With `--hooks`, a `post-merge` hook in git's hooks directory (`core.hooksPath` is honored). After a pull or merge it runs `rco update --name <branch>` in the background, and it always exits 0, even without `rco` on `PATH`. If another post-merge hook is already there, it is kept, and you add the line by hand. `--remove-hooks` deletes the hook only if rco wrote it.
- With `--agents`, a short marked block at the top of each agent instruction file, telling the agent to run `rco update` once and `rco map --for FILE...` before it reads code, and after a compaction to rerun `rco map --for FILE...` instead of rereading the files. `AGENTS.md` is created if it is missing. `CLAUDE.md` gets `@AGENTS.md` inside the block (an agent that reads `CLAUDE.md` skips `AGENTS.md` when both exist), and `GEMINI.md` and `.github/copilot-instructions.md` get the block, but only when they already exist. The block sits between `<!-- rco:begin (rco init --agents) -->` and `<!-- rco:end -->`, after any `---` frontmatter, so a size cap cuts the end of your text and not the pointer. A rerun changes nothing (`kept: current`); rco only ever edits between those markers, keeps the file's line endings, and leaves a block with no end marker alone. A file over 16 KiB gets a warning (devin reads the first 16 KiB; codex caps at 32 KiB). The report names the marked `AGENTS.md` block's size in tokens, using the same estimate as `rco map` (tiktoken `o200k_base`, or characters / 3.5). With `.aider.conf.yml` that does not read `AGENTS.md`, the report asks you to add `read: [AGENTS.md]` by hand. With a `.cursor/` directory and no `.cursor/environment.json`, it writes one whose `install` line pins this rco version and runs `rco update`. Setup per platform and size caps are in [`docs/guide/cloud-agents.md`](https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/cloud-agents.md).

## `rco metrics`

Token-efficiency numbers for one pull request, and a roll-up over many.

- `rco metrics measure --base SHA --head SHA --pr N [--map map.json] --out rco-metrics.json --format json` writes one schema-1 file: bytes and tokens an agent would read without rco (changed files at the head, plus the in-repo files those import, one hop, plus the files that import a changed file whose public signature changed) versus the `rco map --for CHANGED` JSON plus those changed files (the files the agent still opens). A skipped map is a tie. This is the same with/without definition `rco replay` uses. A recompute of 47 the-mill `rco-report` artifacts under the card 1351 definition, before importers were counted, is in [`docs/baseline/pipeline-meter-47.md`](baseline/pipeline-meter-47.md). The file is the same shape already uploaded by adopters that measure this in CI. `rco metrics check FILE` exits 1 if that file is missing or incomplete, so a CI job can fail instead of uploading nothing.
- `rco metrics summary PATH...` reads those files (a path may be a file or a directory of `rco-metrics.json` files) and prints a count, the mean and median `ratio_tokens`, total bytes and tokens saved, and the best and worst PRs (lowest and highest ratio). `--json` is the same as `--format json`. Files of the same pull request and head SHA are counted once. A lower ratio is more savings.
- `rco metrics bypass [--base REV | --days N] [--window-min N] [--events FILE] [--strict]` lists code commits (non-merge, at least one code file) that no `rco map` run preceded. A map run covers a commit when it exited 0 or 1, ran at a HEAD that is the commit's parent or an ancestor of it, and finished (its start plus its duration) no later than the commit and at most `--window-min` minutes (default 240) before it; both edges count as inside. It reads the [events log](design/output-contract.md#events-log) from `.rco/events.jsonl` (or `--events FILE`) and git history over `BASE..HEAD`, or the last `--days` days (default 14) when there is no `--base`; giving both is exit 2. The JSON report has the counts, every commit id and its covering run id, and `map_events` (map runs only, so a bypass run's own log line never changes the report); the text report lists only the uncovered ids. The same inputs give the same bytes. Exit 0, or 1 with `--strict` when any commit is uncovered; a missing or empty events file is exit 2, because events are per machine and an absent log must not read as every commit bypassed. It shows that a map ran before the commit, not that the agent read it, and a map run is not matched to the files the commit edited.
- `python tools/fetch_rco_metrics.py --repo OWNER/NAME --out DIR` downloads recent GitHub `rco-report` artifacts into DIR using the GitHub CLI already authenticated in the environment (`gh auth` or `GH_TOKEN`). It never takes a token flag and never puts a token in a URL or command line. Then run `rco metrics summary DIR`.

## Structural brief (example)

The brief is generated from the contract diff and the caller index. It is not written by a model.

```markdown
### STRUCTURAL UPDATE REQUIRED
Module `auth_service` in the target branch updated its interface contracts.

#### Contract changes (upstream):
- REMOVED: `validateToken(token: string): boolean`
+ ADDED: `validateToken(token: string, options?: AuthOptions): Promise<AuthResult>`

#### Impacted files in your branch:
- `src/controllers/user_controller.ts` (calls `validateToken`)

#### Task:
Update callers in `src/controllers/user_controller.ts` to match the new `AuthResult` signature.
Do not re-read or modify unaffected modules.
```
