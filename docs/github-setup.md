# Configure GitHub for a user repository

This file is optional repository process. To adopt rco the product, `pip install repo-context-optimizer==0.1.9` (or a later release) and `rco init` are enough; see [adopting rco](guide/adopting-rco.md). Use this file if you also want the repository process around it: checks over rules, report-only checks that show facts rather than hard-blocking a merge, and the CI patterns below.

The four CI patterns are each optional. Every section is labelled with when it applies, so an adopting team can take only the parts that fit. This repository is one example of the same design; the files named here are the live implementation, and their details can change. Prefer the design and the links over copying a large workflow.

The lines below are defaults to adapt, not fixed rules. This project uses an independent Validator that passes and merges pull requests, and by default authors do not merge their own PRs; another repository can pick a different passer.

Repo settings are applied by a repo admin; this file is the checklist.

1. [selective pytest](#selective-pytest)
2. [job-level path selection](#job-level-path-selection)
3. [slow checks on the fold](#slow-checks-on-the-fold)
4. [merge queue and auto-merge](#merge-queue-and-auto-merge)

## Check first

Plan and owner decide what you can turn on:

- Rulesets: any public repository; a private one only on a paid plan.
- Merge queue: a public repository owned by an organization, or a private one in an organization on GitHub Enterprise in the cloud. Never on a repository owned by a personal account.

Without them, Validator reviews and merges by hand, and nothing requires its status.

Then read what the repo already has, because the steps below add to it rather than assume a blank repo: `gh api repos/OWNER/REPO/rulesets`, `gh api repos/OWNER/REPO/branches/BRANCH/protection` (404 means none), the merge methods in the repo settings, and the workflows in `.github/workflows/`. Change an existing ruleset rather than adding a second one that overlaps it.

## Repository settings

On the default branch, prefer these defaults, and adapt them to the repo:

- Merge commits by default, so commit history is kept (including release or fold branches merged into the default branch). Leave squash and rebase merge on for when a change needs them. Do not require linear history; it blocks merge commits.
- Enable auto-merge, so Validator can enqueue a passed PR. Arm it only as in [merge queue and auto-merge](#merge-queue-and-auto-merge).
- Delete the head branch on merge.
- Leave update-branch off.
- Require no human code-owner review by default; Validator is the passer.

## Ruleset on the default branch

One active ruleset targeting the default branch. Do not allow bypass for desk apps or admins if you can avoid it. It should have:

- No deletions and no force-pushes.
- Pull request required, with zero approving reviews (Validator's status is the pass, not a GitHub review count), dismiss stale reviews on push, and allow merge commits; squash and rebase stay allowed.
- Required status checks, including:
  - an always-running gate (`ci_gate` in this repository); see [job-level path selection](#job-level-path-selection)
  - product jobs from CI, if you require them individually (a job-level skip reports skipped, which is passing)
  - CodeQL analyze jobs, once added
  - optionally `hidden_code_report`, required only so a crash of the scanner blocks; the scanner itself exits 0 on findings
  - If you install a Validator app, add the status context that app actually posts, once you have seen it. Do not require a `validator_pass` job; this repository does not ship one.

Report-only jobs belong in this list only when a failure means "the check did not run", not "the check found something". Never wrap a report job in `|| echo`; that hides crashes and makes a dead checker look green.

Add a merge queue only when the repo needs one, that is, when several PRs land on the default branch close together and each must pass against the others. Then: merge commit, group when all required checks are green, a generous check timeout, and a `merge_group` trigger on every workflow that has a required job. See [merge queue and auto-merge](#merge-queue-and-auto-merge) for the gate caveat and for when to arm auto-merge. Without a queue, requiring the branch to be up to date is optional: it catches semantic conflicts at the cost of one update per merge.

Keep a second ruleset or tag protection for release tags (`v*`) if you publish them: no updates, no deletions, no force-pushes.

## rco's own jobs

These jobs are report-only: keep them off the required checks and out of the merge-queue gate.

- `rco init` writes `.github/workflows/rco.yml` with one job, `rco`. On a pull request it writes `rco diff`, `rco tests`, and the cross-PR notice (`python -m rco.notice_report`) to the job summary. On a push to the default branch it runs `rco map --preload`. It has no `merge_group` trigger, so a queue does not wait for it.
- The notice ships in the wheel; there is nothing to copy. Its private-repository limit (the checkout drops its token) is in [adopting rco](guide/adopting-rco.md#setup-t0-rco-init).
- Do not copy this repository's `drift_report`, `notice_report`, `diff_affected_report` and `update_store` jobs; the `rco` job covers them.

## Validator GitHub App

Install a dedicated Validator app on the repository. A separate app is the point: the desk that writes a PR must not be the desk that merges it. Suggested permissions:

- `contents`: read and write (checkout, and merge or enqueue)
- `pull_requests`: read and write
- `checks` and `statuses`: read and write (post the `validator` status; read others)
- `actions`: read (see check runs)
- `workflows`: read and write, only if this app will open or merge PRs that edit `.github/workflows/**`. GitHub rejects pushes that touch workflow files unless the token has this permission.
- Administration or merge-queue related permissions as required to enqueue.

Lessons already learned:

- After an app's permissions change, the org must accept the new permissions. Until it does, a freshly minted token still lacks them. Confirm the token's permission set before retrying a push.
- Workflow edits and merge-queue setup are easy to miss when an app is first installed. Grant them on purpose, not as a surprise mid-PR.
- If you add a job that checks a Validator status, it should trust only statuses created by this app's bot login. Anyone with write access can post a status with the same context, so a configurable login (not a hard-coded org name) belongs in the check.

Default: authors, including other desk apps, do not merge, enqueue, auto-merge, or rerun CI on their own PRs.

## Files to copy

The wheel ships only the `rco` package. The process checks below live in this repository, so copy them at the tag of the rco version you install. They are optional CI hardening, not required to run rco.

After you copy them, rewrite `KNOWN_JOBS` in `ci/test_select.py`, the job names in `ci/test-select.toml`, and the `select` job outputs in your CI workflow. Those names are this repository's path-selected jobs (`pytest`, `package`, and the report jobs listed in the map) and will not select another repository's tests until you change them. The copied tools need Python 3.11 or newer. Keep `.githooks/pre-commit` as LF line endings; a CRLF hook will not run.

- `ci/test_select.py`, and `ci/test-select.toml` as a starting map
- `ci/run_selected_tests.py`, if you adopt [selective pytest](#selective-pytest)
- `ci/ci_gate.py` and `.github/workflows/ci_gate.yml`, if you adopt [job-level path selection](#job-level-path-selection)
- `tools/check_hidden_code.py`
- `tools/check_hygiene.py` and `tools/hygiene_words.txt`
- `tools/check_role_trailer.py`, which imports `check_hygiene`, so keep both in `tools/`
- `ci/hygiene.toml`, with `roles` set to your own desks
- `.githooks/pre-commit`
- from `.github/workflows/ci.yml`: the `select`, `hidden_code_report`, `hygiene_report` and `role_trailer_report` jobs

## CI workflow template

Shape your `ci.yml` like this repository's:

- A `select` job that runs `ci/test_select.py` against `ci/test-select.toml`.
- Product jobs (`pytest`, `package`, and the report jobs in the map) that run only when the map selects them. A file that matches no rule runs no path-selected job, and does not fail for being unlisted.
- `hidden_code_report` is in the map: it runs only when a file it scans has changed, and is report-only (no `--strict`). A crash must fail the job.
- Pin actions to a 40-hex SHA, with the version in a comment. Prefer `persist-credentials: false`. Restrict allowed actions in the repo settings and turn on SHA pinning when the plan allows it.
- Add `codeql.yml` and `.github/dependabot.yml` when you are ready. Dependabot should be the one author allowed to change a lock file without a matching manifest change (the hidden-code scanner already exempts it).

Do not copy this repository's `validator.yml`; its jobs check rco itself. `config_tamper` is path-selected. `readme_ledger` (and the SPIN gate it runs first) and `pytest_full` are fold-only: see [slow checks on the fold](#slow-checks-on-the-fold). If you later add a job that checks a Validator app status, give it a configurable app login and run it on the fold into `main`, not on every card pull request.

Add an always-running `ci_gate` as in [job-level path selection](#job-level-path-selection). Skip path-selected jobs at the job level (`if:`), not with a workflow `paths:` filter.

## Test selection

`ci/test-select.toml` is the map. Each `[[rule]]` lists path globs and job names. Unknown job names are an error. A file that matches no rule runs no path-selected job, and does not fail for being unlisted. Jobs that verify pull-request text or commit trailers (`hygiene`, `pr_text`, `role_trailer`) stay out of the map and remain always-on, because they still apply when only documentation changes. How to wire the map, the gate, and `rco tests` is in the four sections below.

An optional `ci/hidden-code.toml` can override the hidden-code scanner:

```toml
map = "ci/test-select.toml"
control_plane = [".github/**"]

[[lock]]
glob = "**/package-lock.json"
manifests = ["package.json"]
```

Flags `--map` and `--control-plane` override the same fields. Defaults match the snippet above, plus common lock files (`poetry.lock`, `uv.lock`, `Pipfile.lock`, `yarn.lock`, `pnpm-lock.yaml`, `requirements*.txt`).

## Selective pytest

When this applies: you run pytest and want each pull request to run only the tests that can see the change, not the full suite. Pin rco 0.1.9 or later in the job that runs the tests, for example `pip install repo-context-optimizer==0.1.9`. 0.1.9 is the first version adopters should pin; a later 0.1.x or 0.2.x release is also fine. 0.2.0 is the likely first public release.

`rco tests BASE HEAD` selects those tests. `--format json` returns `select` as `all` (run every test), `tests` (run the `tests` list) or `none` (run no tests), plus `docs` for changed documentation that picked nothing. `--list` prints only the test paths, one per line. Today those paths are test files. A docs-only change returns `select` of `none`.

Wire it like this:

1. Run `rco tests` against the pull request base and head (full history checkout; pass the SHAs explicitly).
2. If `select` is `tests`, pass that list to pytest.
3. If `select` is `all`, or `rco tests` errors, or it returns an unknown `select` value, or it returns no tests for a source change (including test infra such as `pyproject.toml` or a top-level `conftest.py`), run the full suite.
4. If `select` is `none`, run no tests. Do not run `pytest $(rco tests --list)` in that case: an empty list makes pytest run everything, which is safe but not a skip. Read `select` first.

This repository's runner is [`ci/run_selected_tests.py`](../ci/run_selected_tests.py), called from the `pytest` job in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). The selection rules themselves are in the `rco tests` command; see [commands](commands.md).

Coming later, not shipped yet: `rco tests` will also emit function-level pytest node IDs that pytest can run directly. Until that lands, the list is test file paths.

## Job-level path selection

When this applies: you have several CI jobs and want a change to run only the jobs that verify the files it touches, including when a required check would otherwise stay pending.

Make a map from path patterns to the job that verifies them. This repository's map is [`ci/test-select.toml`](../ci/test-select.toml), read by [`ci/test_select.py`](../ci/test_select.py). A `select` job always runs and writes one output per job. Each product job uses a job-level `if:` so a skip is reported as skipped. A skipped required check counts as passing. A file that matches no rule runs no path-selected job, and does not fail for being unlisted. A docs-only change therefore runs no tests.

The shape of a path-selected job in this repository is:

```yaml
pytest:
  needs: select
  if: needs.select.outputs.pytest == 'true'
```

Do not use a workflow-level `on.paths` filter for a required check. GitHub then never starts the workflow, the check stays pending, and the pull request cannot merge.

Keep an always-running gate. This repository's gate is [`.github/workflows/ci_gate.yml`](../.github/workflows/ci_gate.yml) (check name `ci_gate`) and [`ci/ci_gate.py`](../ci/ci_gate.py). The job uses `if: always()`. It waits for the other pull-request workflows on the same sha, fails if any job is failure or cancelled, and treats skipped and success as ok. It lives in its own workflow because `ci.yml` is a watched file and cannot `needs:` those jobs directly.

The gate must not wait on pull-request-only workflows when the event is `merge_group` or `push`. `pr_text` is the usual case: it runs on pull request events (and comment edits), not in the merge queue. If the gate waits for it there, the queue entry stays pending until the gate times out.

Jobs that verify pull-request text or commit trailers (`hygiene`, `pr_text`, `role_trailer`) stay out of the path map and remain always-on, because they still apply when only documentation changes. `select` and `ci_gate` also always run.

## Slow checks on the fold

When this applies: you have expensive whole-repo checks (a mutation-style model check, a ledger of claims in the README, a full test suite) that should not run on every pull request.

Run them once per fold of a release branch into the default branch, not on every card pull request or every merge. This repository runs `readme_ledger` (the SPIN gate first, then the README claims) and `pytest_full` in [`.github/workflows/validator.yml`](../.github/workflows/validator.yml) only when the event is `workflow_dispatch`, or a pull request from `release/**` into `main`. They are not in `ci/test-select.toml`. Do not require those checks on the release branch or on card pull requests.

## Merge queue and auto-merge

When this applies: you use GitHub auto-merge, a merge queue, or both.

Arm auto-merge only after you have verified that the target branch's ruleset requires the always-running checks (at least `ci_gate`, and any other check that must run on every pull request). If those checks are not required, a red pull request can still merge. When you arm auto-merge on a behind branch, update it first so the checks run against the current target.

A merge queue needs a `merge_group` trigger on every workflow that has a required job, and the same job-level skip pattern as above. A workflow-level `paths` filter on a required check also leaves that check pending in the queue. The gate must not wait on pull-request-only workflows such as `pr_text` during `merge_group` runs.

A reasonable required-check set is `ci_gate` only, or `ci_gate` plus any path-selected job you still want listed (a job-level skip reports skipped, which is passing). Fold-only jobs must not be required on the release branch.

## Hygiene and PR text

`hygiene_report` in `.github/workflows/ci.yml` calls the shared `si4ai/.github` hygiene workflow, pinned to a full commit sha, on every pull request, push to the default branch, and `merge_group`. It stays always-on because it verifies the pull-request text and the diff, including documentation. That workflow runs the same `tools/check_hygiene.py`; this repo keeps its copy for the pre-commit hook. The `ci.yml` job is still report-only (no `--strict`), because `ci.yml` is a watched file. The merge gate is `.github/workflows/hygiene_gate.yml`, which calls the same shared workflow with `strict: true` so identifier findings fail the check (card 1353). It flags non-documentation addresses, home paths with a login segment, emails outside placeholder domains, credential shapes, title-case name tokens that are not ordinary words, typographic marks, byte-order marks, and junk files, in the commit range and in the PR title and body. The report names the kind and the path or commit, never the matched text; a crash fails the job. Flags or `ci/hygiene.toml` tune the words file and options.

`.github/workflows/pr_text.yml` calls the shared pr_text workflow. It scans PR and issue titles and bodies and comments when they are posted or edited, plus a daily sweep, and fails on a hit, because the edit history keeps every revision. Title-case words this repo uses in headings belong in `tools/hygiene_words.txt`.

Once per checkout, turn on the repo hooks with `git config core.hooksPath .githooks`. `pre-commit` runs `tools/check_hygiene.py --staged --strict` on staged blobs (byte-order marks and typographic marks on the whole blob; the other rules on added lines).

`role_trailer_report` runs `tools/check_role_trailer.py` on the same events. Each commit in the range must carry a `Role: <desk>` trailer whose value is in the configured role list. A missing or unknown role is a finding; bot-authored commits may omit the trailer. The job is report-only in CI, and a crash fails it. Whether either job becomes a required check, or whether the trailer feeds a self-merge gate, is a later settings decision.

## What not to copy from a mill-style office

Skip anything that is about one product's database, CLI, or failure-class catalog. The portable parts are the process: the map, the hidden-code report, report-only checks, Validator-as-passer, the merge queue, pinned Actions, CodeQL, and Dependabot.
