# Configure GitHub for a user repository

This file is optional repository process. To adopt rco the product, `pip install repo-context-optimizer==0.3.10` and `rco init` are enough; see [adopting rco](guide/adopting-rco.md). Use this file only if you also want the repository process around it: checks over rules, report-only checks that show facts rather than hard-blocking a merge, and test selection.

The lines below are defaults to adapt, not fixed rules. This project uses an independent Validator that passes and merges pull requests, and by default authors do not merge their own PRs; another repository can pick a different passer.

This is a first draft. Repo settings are applied by a repo admin; this file is the checklist.

## Check first

Plan and owner decide what you can turn on:

- Rulesets: any public repository; a private one only on a paid plan.
- Merge queue: a public repository owned by an organization, or a private one in an organization on GitHub Enterprise in the cloud. Never on a repository owned by a personal account.

Without them, Validator reviews and merges by hand, and nothing requires its status.

Then read what the repo already has, because the steps below add to it rather than assume a blank repo: `gh api repos/OWNER/REPO/rulesets`, `gh api repos/OWNER/REPO/branches/BRANCH/protection` (404 means none), the merge methods in the repo settings, and the workflows in `.github/workflows/`. Change an existing ruleset rather than adding a second one that overlaps it.

## Repository settings

On the default branch, prefer these defaults, and adapt them to the repo:

- Merge commits by default, so commit history is kept (including release or fold branches merged into the default branch). Leave squash and rebase merge on for when a change needs them. Do not require linear history; it blocks merge commits.
- Enable auto-merge, so Validator can enqueue a passed PR.
- Delete the head branch on merge.
- Leave update-branch off.
- Require no human code-owner review by default; Validator is the passer.

## Ruleset on the default branch

One active ruleset targeting the default branch. Do not allow bypass for desk apps or admins if you can avoid it. It should have:

- No deletions and no force-pushes.
- Pull request required, with zero approving reviews (Validator's status is the pass, not a GitHub review count), dismiss stale reviews on push, and allow merge commits; squash and rebase stay allowed.
- Required status checks, including:
  - product jobs from CI (`pytest`, and any other required test job this repository actually runs)
  - CodeQL analyze jobs, once added
  - optionally `hidden_code_report`, required only so a crash of the scanner blocks; the scanner itself exits 0 on findings
  - If you install a Validator app, add the status context that app actually posts, once you have seen it. Do not require a `validator_pass` job; this repository does not ship one.

Report-only jobs belong in this list only when a failure means "the check did not run", not "the check found something". Never wrap a report job in `|| echo`; that hides crashes and makes a dead checker look green.

For the test job itself, `rco init --ci-tests` writes one that runs only the tests `rco tests` selects and never reruns tests on a tree that already passed, so a merge queue, or the push after a squash, rebase or merge commit, does not repeat a pull request's tests ([adopting rco](guide/adopting-rco.md#ci-that-runs-only-the-tests-that-matter-once-per-tree)). This repository's own `pytest` job does the same with `rco tests --passed`.

Add a merge queue only when the repo needs one, that is, when several PRs land on the default branch close together and each must pass against the others. Then: merge commit, group when all required checks are green, a generous check timeout, and a `merge_group` trigger on every workflow that has a required job. Without a queue, requiring the branch to be up to date is optional: it catches semantic conflicts at the cost of one update per merge.

Keep a second ruleset or tag protection for release tags (`v*`) if you publish them: no updates, no deletions, no force-pushes.

## Release branches and the CI gate

A product release uses a `release/X.Y.Z` branch, not `main`, for card
merges. Push the branch first, then create its per-branch merge-queue
ruleset. If the ruleset already exists, disable it, push the branch,
then re-enable the ruleset. Creating or leaving the ruleset active first
blocks the push.

Before arming auto-merge, read the target's ruleset and confirm it
requires the always-running checks. On a release branch, arm with
`gh pr merge N --auto` and no method flag, so the ruleset chooses the
merge method.

`ci_gate` must not poll while it holds a runner. A gate that waits in a
loop takes a runner for the whole wait. On 2026-12-04, 18 polling gates
filled the org's concurrent-job limit, so the test jobs they were
waiting on never got runners: a deadlock, with 80 runs queued. The gate
should be a final job in the same workflow, with `needs:` on the test
jobs and `if: always()`, or a separate workflow that starts on
`workflow_run` completion. It must not start until the jobs it checks
have finished. If gates need a rerun, rerun a few at a time, after the
tests have finished.

A GitHub API rate limit fails the gate red. The message must say it is
a rate limit and give the reset time. Do not wait the limit out in the
job. The fix is fewer API calls: slower polls if any remain, cached
results for a finished run, and no one `gh run watch` process per open
PR at the same time.

A workflow rerun on a Dependabot PR keeps the original event payload, so
`pr_text` and `check_pack` re-read the old PR text. Push a fresh commit
to retrigger those checks on the current text. When a lock file bump
lands, check that it does not drop setuptools or pip.

## Windows tests and the Validator pass on main

Any merge into `main`, whether a release-branch fold or anything else,
runs the Validator pass. The Windows test job runs on a
release fold into `main` (a pull request from `release/*`) and on a
`v*` tag, not on every merge into `main`. The macOS job is dropped from
the gate plan until it can run reliably on hosted runners. A Windows failure blocks
that run. Other pull requests into `main`, card PRs, and merge-queue
runs into `release/**` skip Windows.

Linux tests catch functionality. Windows catches only platform issues:
paths and drive letters, case-insensitive compares, CRLF line endings,
file locking on delete or rename, the default cp1252 encoding, and
differences in processes and shell quoting.

Prefer landing PRs, Dependabot included, through the release-branch
fold rather than straight into `main`. This is a preference, not a
`dependabot.yml` rule.

This repository added the Windows job in commit `4a3110d` on
2026-12-03 (card 1225), as an advisory job. `pytest_windows` now runs
the full suite only on a release fold into `main` and on a `v*`
tag. `continue-on-error` is off, and `ci_gate` fails the merge when
that Windows run is missing, skipped, or red.

## rco's own jobs

These jobs are report-only: keep them off the required checks and out of the merge-queue gate.

- `rco init` writes `.github/workflows/rco.yml` with one job, `rco`. On a pull request it writes `rco diff`, `rco tests` and `rco merge-check` against the other open PRs into the same base to the job summary and to a check run named `rco-report` that a bot can read through the API (the job has `checks: write`; neutral, so it blocks nothing; skipped for a fork's pull request). On a push to the default branch it runs `rco map --preload --name <branch>`. It has no `merge_group` trigger, so a queue does not wait for it.
- The cross-PR check ships in the wheel; there is nothing to copy. Its private-repository limit (the checkout drops its token) is in [adopting rco](guide/adopting-rco.md#setup-t0-rco-init).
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

After you copy them, rewrite `KNOWN_JOBS` in `ci/test_select.py`, the job names in `ci/test-select.toml`, and the `select` job outputs in your CI workflow. Those names are this repository's `pytest` and `spin` jobs and will not select another repository's tests until you change them. The copied tools need Python 3.11 or newer. Keep `.githooks/pre-commit` as LF line endings; a CRLF hook will not run.

- `ci/test_select.py`, and `ci/test-select.toml` as a starting map
- `ci/test_select.py --map-report` runs the test-select map checks; the hidden-code scan itself is `rco suspects --diff`
- `tools/hygiene_words.txt` (the scanners themselves are si4ai/.github `tools/check_hygiene.py` and `tools/check_role_trailer.py`; the workflows check them out at the pin, so copy no scanner)
- `ci/hygiene.toml`, with `roles` set to your own desks
- `.githooks/pre-commit` (si4ai/.github `templates/githooks/hook`, unchanged)
- from `.github/workflows/ci.yml`: the `select`, `hidden_code_report`, `hygiene` and `role_trailer_report` jobs

## CI workflow template

Shape your `ci.yml` like this repository's:

- A `select` job that runs `ci/test_select.py` against `ci/test-select.toml`.
- Product jobs (`pytest`, and others) that run only when the map selects them. A file that matches no rule runs no product job.
- `hidden_code_report`, **outside** the map, on every pull request, push to the default branch, and (once a queue exists) `merge_group`. The job is report-only: no `--strict`. A crash must fail the job.
- Pin actions to a 40-hex SHA, with the version in a comment. Prefer `persist-credentials: false`. Restrict allowed actions in the repo settings and turn on SHA pinning when the plan allows it.
- Add `codeql.yml` and `.github/dependabot.yml` when you are ready. Dependabot should be the one author allowed to change a lock file without a matching manifest change (a lock file changed alone is listed by `rco suspects --diff`).

Do not copy this repository's validator jobs (`readme_ledger`, `pytest_full`, `config_tamper` in `ci.yml`); its jobs (`readme_ledger`, `config_tamper`) check rco itself. If you later add a job that checks a Validator app status, give it a configurable app login and run it on `pull_request` and `merge_group`.

## Test selection

`ci/test-select.toml` is the map. Each `[[rule]]` lists path globs and job names. Unknown job names are an error. Keep report-only scans that exist to catch unmapped files **out** of this map, or they will not run on the files they are meant to catch.

The hidden-code report runs `rco suspects --diff BASE HEAD` on the change, then `ci/test_select.py --map-report --base BASE --head HEAD`, which lists changed files that can run code and that no rule of `ci/test-select.toml` matches, and path patterns removed from that map. `rco suspects --ignore GLOB` skips paths.

## Hygiene and PR text

The `hygiene` job in `.github/workflows/ci.yml` calls the shared `si4ai/.github` hygiene workflow, pinned to a full commit sha, once per event, on every pull request, push to the default branch, and `merge_group`. That workflow runs si4ai/.github `tools/check_hygiene.py` at the pin; this repo keeps no copy. The call is the merge gate (card 1353): `strict: true`, so identifier findings fail the check, and `rco_reports: true`, so the same run emits the rco contract reports. `ci_gate` needs it, and main requires `hygiene / hygiene_report` by name (the shared workflow's job name). It flags non-documentation addresses, home paths with a login segment, emails outside placeholder domains, credential shapes, title-case name tokens that are not ordinary words, typographic marks, byte-order marks, and junk files, in the commit range and in the PR title and body. The report names the kind and the path or commit, never the matched text; a crash fails the job. Flags or `ci/hygiene.toml` tune the words file and options.

The `pr_text` job in `ci.yml` calls the shared pr_text workflow for pull requests (opened, synchronize, reopened, edited), inside the gate. `.github/workflows/pr_text.yml` keeps the issue, comment and daily sweeps outside the gate. Together they scan PR and issue titles and bodies and comments when they are posted or edited, plus a daily sweep, and fails on a hit, because the edit history keeps every revision. Title-case words this repo uses in headings belong in `tools/hygiene_words.txt`.

Once per checkout, turn on the repo hooks with `git config core.hooksPath .githooks`. `pre-commit` is the shared hook shim: it fetches si4ai/.github at the workflows' pin into `.git/si4ai-shared/` and runs its `check_hygiene.py --staged --strict` on staged blobs (byte-order marks and typographic marks on the whole blob; the other rules on added lines).

`role_trailer_report` runs si4ai/.github `tools/check_role_trailer.py` (at the pin) on the same events. Each commit in the range must carry a `Role: <desk>` trailer whose value is in the configured role list. A missing or unknown role is a finding; bot-authored commits may omit the trailer. The job is report-only in CI, and a crash fails it. Whether either job becomes a required check, or whether the trailer feeds a self-merge gate, is a later settings decision.

## What not to copy from a mill-style office

Skip anything that is about one product's database, CLI, or failure-class catalog. The portable parts are the process: the map, the hidden-code report, report-only checks, Validator-as-passer, the merge queue, pinned Actions, CodeQL, and Dependabot.
