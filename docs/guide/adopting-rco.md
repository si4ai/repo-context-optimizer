# adopting rco from T0 to TN

Written against rco 0.4.13 and its fourteen commands: `map`, `tree`, `forest`, `diff`, `tests`, `touch`, `merge-check`, `suspects`, `baseline`, `verify`, `fingerprint`, `init`, `mcp` and `conform`. All thirteen are in the 0.4.13 CLI (see [fingerprint](#narrowing-shared-code-with-an-output-fingerprint-optional)); if you install a different version, check its CHANGELOG first.

This guide answers three questions for any repository: what to set up, where it goes, and why. It covers each stage of a repo's life, from setup (T0) to steady state (TN), for each repo type and each release approach. For the repository around rco (settings, rulesets, pinned Actions, reports), see [GitHub setup](../github-setup.md). That page also has four optional CI patterns for rco 0.2.0 or later, each labelled with when it applies: selective pytest with `rco tests`, job-level path selection with an always-running gate, slow whole-repo checks only when a release branch folds into main, and auto-merge only when the target requires those always-running checks.

## bottom line

- rco is a report tool. Every place it goes in a pipeline is advisory: a job that shows facts and never blocks a merge. Exit 1 means "findings", not "failure". Exit 2 (usage error) and 3 (internal error) fail the job.
- Setup is one command: `pip install repo-context-optimizer`, then `rco init` at the top of your checkout. It writes `rco.toml` and `.github/workflows/rco.yml`. On a pull request that workflow puts `rco diff`, `rco tests` and `rco merge-check` against the other open PRs into the job summary and a check run named `rco-report`. On a push to the default branch it runs `rco map --preload`. Add `--metrics` to also run `rco baseline --pr` and upload the `rco-report` artifact (re-init does not overwrite an existing workflow; remove it first if you want the opt-in). rco itself needs nothing copied from the rco repository; the Files to copy list in github-setup.md is optional CI hardening.
- Not in the `rco init` workflow: `rco merge-check --order` and `rco verify`. Add them by hand if you want them (see the stage table).
- What does not work today: LLM prose (off by design), the mill and MCP backends, and notices sent by mail.
- Always pass an explicit base and head in CI, and check out full history. The default base looks for `origin/HEAD`, `main` or `master`, and a CI checkout often has none of them. The `rco init` workflow already does both.

## How to choose

Answer three questions, then read your rows off the tables below.

1. Repo type: Python, polyglot, monorepo, has submodules, uses LFS, or empty? See [repo types](#repo-types).
2. Release approach: how do changes reach a release? trunk (PRs straight to main), branch folding (release branches), Git flow, maintenance lines, tag-driven? See [Release approaches](#release-approaches).
3. Merge option: squash, merge commit, rebase, merge queue, or direct pushes? This sets which commits rco compares after a merge.

Then start from the [stage table](#stages-t0-to-tn) and apply the "what differs" notes for your type and approach.

## setup (T0): `rco init`

Check first: rco needs Python 3.12 or newer. The workflow it writes runs on GitHub Actions.

```
pip install repo-context-optimizer
cd your-repo
rco init            # add --hooks for the post-merge hook; add --metrics to upload rco-metrics.json
                    # add --agents to point coding agents at rco map
                    # add --ci-tests for CI that runs only the tests that matter, once per tree
```

Output formats: the default follows who reads the output. `rco tree`, `rco forest`, `rco diff`, `rco merge-check`, `rco suspects`, `rco init`, `rco touch`, `rco map --for`, `rco map --doc-sync`, `rco map --preload` and `rco tests` (a compact paged summary) print Markdown by default; outputs meant for slicing by field or for scripts (`rco verify`, `rco baseline`, `rco fingerprint`, the whole-repo `rco map`, and `rco map --list/--search/--get`) print JSON by default. Add `--json` (or `--format json`) when a script slices the report, and `--md` (or `--format md`) when you want to read the whole report yourself.

`rco init` writes only files that are not there yet, and reports each one as wrote or kept:

- `rco.toml`: every setting commented out, so the defaults apply until you edit a line.
- `.github/workflows/rco.yml`: one job, `ubuntu-latest`, Python 3.12, actions pinned to full SHAs, `fetch-depth: 0`, and `permissions: contents: read, pull-requests: read, checks: write` (the last one lets the job post its `rco-report` check run). It installs `repo-context-optimizer==` the version that wrote it.
  - On `pull_request`: base = `git merge-base` of the PR base and head. It runs `rco diff`, `rco tests`, then `rco merge-check` against the other open PRs into the same base branch (listed with `gh api` and fetched as `pr-N`). The step fails only if one of them exits 2 or 3.
  - On `push` to the default branch: `rco map --preload --name <branch>`, with `.rco/` kept in `actions/cache`.
- With `--hooks`: a `post-merge` hook that runs `rco map --preload --name <branch>` in the background and always exits 0. `--remove-hooks` deletes it only if rco wrote it.
- With `--agents`: a marked block at the top of `AGENTS.md` (created if missing), and of `CLAUDE.md` (as `@AGENTS.md`), `GEMINI.md` and `.github/copilot-instructions.md` when they exist, telling an agent to run `rco map --for FILE...` before it reads code. It also writes the MCP client config `.mcp.json` (and `.cursor/mcp.json` when `.cursor/` exists), which starts `rco mcp`, unless that file already exists. A second run leaves it as is; rco edits only between its markers. See [`rco init`](../commands.md#rco-init---hooks---remove-hooks---no-config---no-ci---metrics---agents).

## CI that runs only the tests that matter, once per tree

`rco init --ci-tests` writes `.github/workflows/rco-tests.yml`, a pytest job for `pull_request`, `merge_group` and pushes to the default branch. It runs only the tests `rco tests` selects, and it never reruns tests on code that already passed:

| The tree under test | What runs |
|---|---|
| already passed (same git tree as a green run) | nothing: `rco tests --passed` selects no test |
| changed since a green tree (the base moved, other PRs ahead in a merge queue) | only the tests for the diff from the nearest green tree |
| no green tree found | the usual selection for the change |

It is keyed on the git tree, not on how the change landed:

| How a change lands | Run that reuses the pass | Why it matches |
|---|---|---|
| merge queue, any method | the `merge_group` run | the queue commit has the tree the PR tested when the base did not move; the lookup finds the PR head from the queue commit's second parent or the PR number in `gh-readonly-queue/<base>/pr-<n>-<base sha>` |
| squash | the push to the default branch | the squash commit's tree is the PR's tested merge tree |
| rebase | the push to the default branch | the last rebased commit's tree is the same |
| merge commit | the push to the default branch | the merge commit's tree is the same |
| any of these after the base moved | the same runs | incremental: only the tests for the files that moved |

How it works:

1. After the tests pass, each matrix leg saves `rco tests --record` as the name of a small artifact: `rco-passed-<tree>-<parent>-<parent>-env<digest>`. The digest covers the runtime, os, arch, libc, the container image, resolved dependencies and the matrix leg, so a pass on one leg (Python 3.11) never skips another (3.13); [test environments](test-environments.md) lists what each language feeds it and what is not detected. On a pull request the commit tested is GitHub's merge commit, which no branch keeps; its two parents let a later run rebuild that tree with `git merge-tree`.
2. Each run reads the records of earlier green runs of the same workflow on its own sha, its first parent, the PR head (on a pull request; in the queue, the queue commit's second parent and the head of the PR numbered in the queue branch name, which needs `pull-requests: read`) and, on a push, the PRs the pushed commit came from.
3. It runs `rco tests BASE HEAD --passed RECORD...`. Only records with this leg's environment digest count. rco skips when a record's tree is the tree of `HEAD`, otherwise diffs from the nearest record whose tree it has or can rebuild exactly, otherwise uses `BASE`. A record rco cannot use never skips anything.

Copy the steps into an existing workflow instead if you prefer; keep the record step last, so only a green run records. Notes:

- Save a record only after the tests passed on that tree; rco cannot check that.
- The lookup needs `actions: read`, `pull-requests: read` (the PR head in the queue) and the `gh` CLI. A failed lookup only means fewer records, so the usual selection runs.
- On a private repository the checkout drops its token, so fetching the PR head for a rebuild fails; a tree that already passed still skips, and anything else runs the usual selection.
- A merge queue that requires this job gets a passing check when it selects no test.

Before or after setup, `pip install "repo-context-optimizer[tokens]"` and `rco baseline` print a per-commit estimate of what rco would send for your last 10 code commits; `rco baseline --grep` estimates grep plus ctags on the same commits. It needs no store and edits no file; with `.rco/` present it appends its one line to the events log.

Then commit the two files (and, with `--agents`, each file the report lists as wrote, added or updated), open a PR, and read the job summary on the workflow run page. A bot cannot read that page through the API, so the same report is also the summary of a check run named `rco-report`, which it can. Keep the `rco` job out of your required checks.

Limits of the generated workflow:

- It has no `merge_group` trigger, so a merge queue does not run it. That is right while it is advisory.
- The cross-PR step needs the `gh` CLI (present on GitHub-hosted runners) and `GH_TOKEN`, which the workflow sets to `github.token`.
- The checkout drops its token (`persist-credentials: false`). On a private repository, fetching another PR's head then fails and the cross-PR step exits 3. Either let the checkout keep its token or delete those lines from the step.
- If your repo already has a CI workflow and you want rco inside it, copy the `rco` job from the generated `rco.yml` instead of keeping two files.

## Narrowing shared code with an output fingerprint (optional)

Shared code (a parser, a scanner, a renderer) is reached by the tests of every module that uses it, so `rco tests` runs most of the suite for any change to it, even a refactor that changes no output. A `[[tests.fingerprint]]` entry in `rco.toml` lets the selection ask what changed instead. It is opt-in, per scope, and a repo without one gets the usual selection.

```toml
[[tests.fingerprint]]
paths = ["src/pkg/render.py"]                 # the scope: a module, a subtree, any globs
own = ["tests/test_render.py"]                # the scope's own tests, always run
command = ["rco", "fingerprint", "--path", "src", "--call", "pkg.render:render",
           "--key", "html", "--key", "text", "--dir", "tests", "--source-strings",
           "--generate", "2000", "--seed", "1", "--pieces-json", "[\"<\", \"&\", \"a\", \" \"]"]
entry = ["render"]                            # optional: what the command calls
```

When every changed file is in `paths`, `rco tests` runs `command` on a copy of the BASE tree and of the HEAD tree. No key changed: only `own` runs. Some keys changed: `own`, the selected tests that name a changed key, and the selected tests that name no key. A failing command, a change outside `paths`, or `--cautious` gives the usual selection. In this repo a refactor of the shared scanner that changes no output runs 2 test files instead of about 170.

- When it is worth it: one module many others call, a fixed corpus that exercises it (test data, the strings in the tests, generated text), output that is deterministic, and keys that split it (a format, a plugin, a mode) so a real change still runs the tests that care.
- `rco fingerprint` fits a Python function called as `func(text, arg)`. For any other language or shape, give your own `command`: any program run from the top of the tree that prints a JSON object of keys to hashes.
- What it can miss: output for an input the corpus does not hold, output the command does not read (time, order, side effects), a key the command does not list, and helpers the scope shares with code outside `entry`. A key one side lacks counts as changed. Keep the CI job that records full passes on `--cautious` (the `rco init --ci-tests` workflow does); `--cautious` never narrows by fingerprint.

Details: [test selection](test-selection.md#scope-not-language) and [`rco fingerprint`](../commands.md).

## The local store

`rco map` fills a SQLite cache at `.rco/rco.db` as it reads, and `rco map --preload` fills it ahead of time (the default; `rco.toml` can move it). It is per checkout and rebuilt from git, so nothing is shared or synced between people or agents. First use adds `.rco/` to `.git/info/exclude`, never to `.gitignore`. The store runs in WAL mode, which needs every process on one machine: never put it on a network share or on a host that several users share. Cross-checkout views come from GitHub instead: the CI cache of `.rco/` and `rco merge-check`, which reads open PR heads. A shared store would be a backend adapter, which is designed but not shipped. `rco map --clear` empties it; the next `rco map` refills it.

## capability legend

Codes are used in every table and diagram. Shipped = in the 0.4.13 CLI or wheel. NOT SHIPPED = planned in the [roadmap](../design/roadmap.md) or design docs.

### shipped in 0.4.13

| Code | Command | what it answers | Exit codes |
|---|---|---|---|
| TR | `rco tree [SHA]` | what are the public contracts (functions, classes, argparse flags, SQL tables, routes, and the bundled languages) at this commit? | 0 |
| FO | `rco forest [SHA]` | How do modules depend on each other, and what are the entry points? | 0 |
| PK | `rco map --for FILES` | what do I need to know before I edit these files? Markdown by default (`--format json` for JSON): Forest entries of the owning and one-hop modules, Trees of the files they import, and each file's `parts` and what `changed` | 0; 1 if stored prose is stale |
| LK | `rco map --list` / `--search` / `--get` | where is this name, and what is its signature? A JSON list of nodes | 0 |
| PL | `rco map --preload [SHA] --name P` | fill the cache for a commit ahead of time and move pointer P forward | 0; refuses to move backwards |
| CL | `rco map --clear [--name P]` | empty this repo's cache, never git or sources | 0 |
| DF | `rco diff BASE HEAD` | Which contracts changed between two commits, and who calls them (qualified, not by bare name)? | 0 none, 1 changes |
| SG | `rco diff --staged` / `--worktree` | which contracts does my uncommitted change touch? | 0 none, 1 changes |
| TS | `rco tests [BASE] [HEAD] [--passed RECORD]` | which tests can see this change, and which did not already pass on this tree? | 0 |
| MC | `rco merge-check BRANCH... [--onto T] [--base B --head H]` | does my branch conflict with the target, and which other open branches use what this PR changed? | 0; 1 only on a text conflict |
| OR | `rco merge-check --order BRANCH BRANCH...` | what does each branch change that another uses, which tests see both, and in what order should they merge? | 0 clean, 1 findings |
| BL | `rco baseline [--last N] [--since DATE] [--pr N] [--grep]` | what would rco send on my last N code commits, since DATE, or for pull request N, and what would grep plus ctags send? A labelled estimate, not an agent measurement | 0; 2 if no commit qualifies |
| VF | `rco verify [SHA] --schema/--openapi/--help-text` | does the map match a real schema dump, OpenAPI file or `--help` output? | 0 ok, 1 findings |
| FP | `rco fingerprint --call MODULE:FUNCTION --key K ...` (0.2.2) | did a change to shared code change its output? One sha256 per key of a function's output over a fixed corpus, for a `[[tests.fingerprint]]` entry | 0; 2 usage; 3 when the function fails |
| IN | `rco init [--hooks] [--metrics] [--ci-tests]` | set up `rco.toml`, a CI workflow (DF, TS, MC on PRs; PL on push; optional BL `--pr` artifact), an optional test workflow that runs each tree's tests once, and hooks in one step | 0 |
| AG | `rco init --agents` | point agent instruction files at `rco map` with one marked block; see [Cloud agents and rco](cloud-agents.md) | 0 |
| EV | `.rco/events.jsonl` | one line per rco run, once `.rco/` exists: what ran, its exit, the store pointer and HEAD | n/a |
| HK | post-merge hook from `rco init --hooks` | keep the cache current after each merge | 0 |
| LG | bundled parsers | JavaScript/TypeScript, Go, Rust, shell, PowerShell and the other languages in the [support matrix](../support-matrix.md) | n/a |
| MO | modules from `rco.toml`, then `package.json` / `Cargo.toml`, then directories | n/a | n/a |
| CF | `rco.toml` settings and backend choice (`sqlite` or an entry point adapter) | n/a | n/a |
| SS | a store cached across CI runs | n/a | n/a |

Exit 2 = usage error, exit 3 = internal error, for every command. A CI job should pass on 0 and 1 and fail on 2 and 3.

### NOT SHIPPED

| Code | Item | source |
|---|---|---|
| LP | LLM prose | hook exists, off by design |
| MB | mill backend extra | [storage backends](../design/storage-backends.md); design only |
| MA | MCP backend / adapter | [roadmap](../design/roadmap.md) |
| NM | notices sent by mail through a backend | [storage backends](../design/storage-backends.md) |

A merge webhook still needs your own server. `rco merge-check --planned` compares a card's planned file list with other cards and open branches at claim time. Merge planning beyond that (lanes, line-level collisions) is still [a proposal](../design/merge-planning.md).

## stages T0 to TN

```mermaid
flowchart LR
  T0["T0 repo setup<br/>IN: rco.toml and rco.yml<br/>(DF TS MC, push PL)"]
  T1["T1 first clone<br/>install rco, Python 3.12+<br/>optional PL to warm the cache"]
  T2["T2 start work<br/>use PK on the files<br/>you will touch"]
  T3["T3 local commits<br/>pre-commit: none<br/>pre-push: DF"]
  T4["T4 PR CI<br/>DF TS MC in the<br/>job summary"]
  T5["T5 review<br/>reviewer reads the report,<br/>runs own DF"]
  T6["T6 merge<br/>queue: skip or pass<br/>push: PL, MC open PRs"]
  T7["T7 release<br/>DF last tag..new tag"]
  TN["TN steady state<br/>cache store, MC sweeps,<br/>BL over a window"]
  T0 --> T1 --> T2 --> T3 --> T4 --> T5 --> T6 --> T7 --> TN
  TN -.-> T2
```

| stage | what to do | Where | Required? | Why | in the `rco init` workflow? |
|---|---|---|---|---|---|
| T0 setup | install rco; run `rco init` (IN); commit `rco.toml` and the workflow | `rco.toml`, `.github/workflows/rco.yml`; repo settings per [GitHub setup](../github-setup.md) | advisory; keep rco jobs out of required checks | the job shows contract facts on every PR without blocking anyone | yes |
| T1 first clone | `pip install`; optionally `rco map --preload` once | contributing doc | advisory | the map fills its cache on first read anyway; preload only moves that cost earlier | n/a; needs Python 3.12+ |
| T2 start work | `rco map --for <files>` | contributing doc, agent instructions | advisory | the agent starts from the contracts, not by reading whole modules | n/a |
| T3 local commits | nothing at pre-commit; at pre-push, `rco diff $(git merge-base origin/<base> HEAD) HEAD` | `.githooks/pre-push` | advisory, always exit 0 | catches contract changes before they leave the machine | no; you write the hook. `rco diff --staged` (SG) works at commit time |
| T4 PR CI | DF with base = merge-base of PR base and head; TS; MC against other open PR heads | `rco.yml` on `pull_request`, `fetch-depth: 0`, `pull-requests: read` for MC | advisory | reviewers see changed contracts and cross-PR overlap | yes for DF, TS, MC |
| T5 review | read the report; run your own DF; still read the code | reviewer checklist | advisory | DF lists public contract changes, not every behavior change | n/a |
| T6 merge | merge_group: skip rco jobs (or run them, if you made them required); after merge: PL `--name <branch>` and MC other open PRs `--onto <branch>` | `rco.yml` on `push` to each target branch | advisory | the map follows the branch; open PRs learn what moved under them | PL on the default branch, with the store cached (SS); add MC and other branches by hand |
| T7 release | DF from the last release tag to the new one as contract notes | release workflow or release checklist | advisory | release notes for contracts at zero tokens | no; add by hand |
| TN steady | BL over a window on a schedule to watch the saving; VF against captured outputs if you keep them; MC sweeps | a scheduled workflow, `actions/cache` for `.rco/` | advisory | keeps the map honest and current | the cache yes; the rest by hand |

## repo types

| Type | what rco does | How the pipeline differs |
|---|---|---|
| Small Python | modules from the package layout; Trees with functions, classes, argparse flags and callers | none: use the stage table as is |
| polyglot | bundled parsers (LG) for the languages in the [support matrix](../support-matrix.md); other languages become file outlines, with no error | DF and MC only see contracts in the parsed languages. For other languages, MC reports files changed on both sides. Do not read "no contract changes" as "safe" there |
| Large monorepo | the map re-extracts only changed modules; modules come from `rco.toml`, then `package.json` / `Cargo.toml`, then directories (MO) | use `--for` on every map; cache `.rco/` in CI. Per-package releases are not modeled |
| submodules | skipped | contracts inside submodules are invisible; run rco in the submodule's own repo |
| LFS | pointer files are opaque and not fetched | none; no need for `lfs: true` on checkout |
| Empty | a repo with no commits gives an empty map, tree and forest, exit 0 | make the first commit before the PR job means anything |

## Release approaches

Every approach uses the same rule for pull requests: base = `git merge-base <PR base sha> <PR head sha>`, head = PR head. What changes is which branches get a push job, and what PL and MC point at.

| Approach | PR run | After merge (push) | Merge queue | Main caveat |
|---|---|---|---|---|
| trunk + squash (GitHub flow) | DF TS MC | DF before..after (one squash commit), PL `--name main`, MC open PRs `--onto main` | n/a | per-commit history is gone; fine for rco, which compares trees |
| trunk + merge commits | same | same; before..after spans the merge | n/a | none for rco |
| trunk + rebase merge | same | same; before..after spans the rebased commits | n/a | PR-time SHAs never reach main; cite main SHAs in notes |
| Merge queue (any method) | same | push after the queue lands | merge_group: base_sha..head_sha. Skip rco jobs there, or run them if required. Tests: `rco init --ci-tests` skips when the queue commit has the PR's tested tree, else runs only the tests for what moved since (PR #190's queue run: 48 test files, 197 test IDs, where it ran 934 tests) ([CI once per tree](#ci-that-runs-only-the-tests-that-matter-once-per-tree)) | a required job that skips blocks the queue |
| Branch folding (release branches) | feature PR into `release/X`: base = merge-base with `release/X`. Release PR into main: DF = whole release | push to `release/X`: PL `--name release-X`, MC feature PRs `--onto release/X`. Push to main: PL `--name main` | as above | default base is main; always pass the release branch base explicitly |
| Git flow | feature PRs into `develop`; release and hotfix PRs into main | PL per branch (`develop`, `main`); after a hotfix, MC `develop --onto main` | as above | same base caveat as folding |
| maintenance lines with backports | backport PR into `maint/X`: base = merge-base with `maint/X` | PL `--name maint-X` | as above | each line keeps its own pointer |
| stacked PRs | base = the parent PR branch; DF shows only this layer | rerun when the parent lands and GitHub retargets | as above | MC sees the stack as overlapping |
| forks | `pull_request` from a fork: read-only token; DF and MC still work | as trunk | as above | never use `pull_request_target` to check out fork code |
| direct pushes, no protection | none: no PR, so no MC | push job: DF before..after, PL; pre-push hook is the early warning | n/a | a force push makes `before` a non-ancestor; PL refuses it, as designed |
| Tag-driven releases (semantic-release, release-please) | release PR: DF last tag..HEAD as contract notes | on tag: DF previous tag..tag | as above | rco does not suggest a version bump; a human decides |

### Branch folding vs no folding

This repository runs the full Windows suite on a release fold into main
(a pull request from `release/*` whose base is `main`) and on a `v*`
tag, not on every merge into main. A red run blocks that run. Other
merges into `main`, and work that targets a release branch, do not run
it.


```mermaid
flowchart LR
  subgraph fold["branch folding"]
    direction LR
    c1["feature branch"] -->|"PR: DF TS MC<br/>base = merge-base(release/X, feature)"| r1["release/X"]
    r1 -->|"push: PL --name release-X<br/>MC other feature PRs --onto release/X"| r1
    r1 -->|"release PR: DF merge-base(main, release/X)..release/X<br/>= contract notes for the release"| m1["main"]
    m1 -->|"push: PL --name main<br/>MC next release --onto main"| t1["tag"]
  end
  subgraph trunk["no folding"]
    direction LR
    f2["feature branch"] -->|"PR: DF TS MC<br/>base = merge-base(main, head)"| m2["main"]
    m2 -->|"push: PL, MC open PRs"| t2["tag"]
  end
```

### Git flow

```mermaid
flowchart LR
  f["feature"] -->|"PR: DF TS MC, base develop"| d["develop"]
  d -->|"push: PL --name develop"| d
  d --> r["release/X"] -->|"PR: DF = release contract notes"| m["main"]
  h["hotfix"] -->|"PR: DF, base main"| m
  m -->|"push: PL --name main<br/>MC develop --onto main"| d
```

### maintenance lines with backports

```mermaid
flowchart LR
  m["main"] -->|"cherry-pick"| b["backport PR"]
  b -->|"PR: DF base maint/X"| x["maint/X"]
  x -->|"push: PL --name maint-X"| tag["patch tag"]
```

### direct pushes, no protection

```mermaid
flowchart LR
  l["local commits"] -->|"pre-push hook: DF<br/>advisory"| m["main"]
  m -->|"push job: DF before..after,<br/>PL"| m
  n["MC: impossible, no PR"]
```

### Tag-driven releases

```mermaid
flowchart LR
  m["main"] --> rp["release PR (release-please)"]
  rp -->|"DF last tag..HEAD<br/>= contract notes"| t["tag vX"]
  t -->|"release job: DF prev tag..tag"| p["publish"]
```

## Agents on demand: the map without LLM tokens

Outside any pipeline, an agent can ask rco at any time. Answers are computed from git objects with no model, no keys and no network. The LLM prose path is off; prose is mined from docstrings and READMEs.

For agents that start from a fresh checkout (Cursor, Codex, Devin and the like), see [Cloud agents and rco](cloud-agents.md).

| question the agent has | Command |
|---|---|
| what are the public contracts of this module? | `rco tree --for <path>` |
| How is the repo put together, and what depends on what? | `rco forest` |
| what do I need before editing these files? | `rco map --for <files>` (Markdown by default) |
| what did this branch change in contracts, and who calls them? | `rco diff <merge-base> HEAD` |
| where is this name defined, and what is its signature? | `rco map --get <name> --format json` |
| Will my branch break against the target? | `rco merge-check <branch> --onto <target>` |
| Which tests should I run for my change? | `rco tests --worktree` |

## cold adoption pass on md2xarticle

A cold pass on 2026-12-21 (PT) followed this guide on `si4ai/md2xarticle` at `6c1f5ce`, the commit before that repository adopted rco, with `repo-context-optimizer` 0.3.6 from the package index in a fresh virtualenv and only this guide and `rco --help` as instructions.

| step | command | result |
|---|---|---|
| install | `pip install repo-context-optimizer==0.3.6` | `rco 0.3.6`; `rco --help` lists 13 commands, `mcp` included |
| T0 | `rco init` | wrote `rco.toml` and `.github/workflows/rco.yml`; the report is JSON |
| T1 | `rco forest`, `rco map --preload` | forest is JSON; preload printed a Markdown summary in 0.4 s and added `.rco/` to `.git/info/exclude` |
| T2 | `rco map --for src/md2xarticle/pipeline.py` | Markdown; stderr `rco: map 1k tok vs 2.7k (1 files)` |
| T3 | `rco diff HEAD~4 HEAD~3 --format md`, `rco tests HEAD~4 HEAD~3` | 32 contract changes and 1 doc-only change; `rco: tests 18/28` |
| agents | `rco init --agents` | wrote `AGENTS.md` and `.mcp.json`; kept `rco.toml` and the workflow |
| tests | the repository's own `pytest` | 444 passed |

Guesses and fixes made here:

- The command count: the guide said twelve, and `rco --help` lists thirteen. Fixed above.
- The workflow permissions: the guide left out `checks: write`, which the generated workflow sets. Fixed above.
- Output format: `rco init`, `rco forest`, `rco diff`, `rco tests` and `rco baseline` printed JSON, and the guide did not say so. The formats line under [setup](#setup-t0-rco-init) now says it.
- The preload summary says `queued for prose`, although prose generation is off. No step needed it; left as is.

No step needed the rco repository: this guide is linked from the README and the wheel metadata.

## known issues

- `rco diff` with no arguments fails in a detached CI checkout that has no `main`, and `HEAD~1` fails in a shallow clone. Use `fetch-depth: 0` and explicit SHAs, as the `rco init` workflow does.
- The package needs Python 3.12+. Repos that test on 3.10 or 3.11 need a separate 3.12 job for rco. The `rco init` workflow is one.
- On a private repository, the cross-PR step in the `rco init` workflow cannot fetch other PR heads while the checkout drops its token; see [setup](#setup-t0-rco-init).

## OS jobs

A repository that runs its tests on Linux, Windows and macOS can run, on Windows and macOS, only the tests that matter there: `rco tests --os windows --list` and `rco tests --os macos --list`. See [OS test selection](os-test-selection.md).
