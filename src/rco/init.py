"""`rco init`: one-step setup for a repo (config, CI report job, local hook).

Writes, only where nothing is there yet:

- `rco.toml`: every setting, commented out, so it changes nothing until edited.
- `.github/workflows/rco.yml`: on a pull request, a job summary with
  `rco diff`, `rco tests` and `rco merge-check` against the other open PRs
  into the same base (listed with `gh api`, fetched as pr/N), and the same
  report as the summary of a neutral check run named `rco-report` (a bot
  cannot read a job summary through the API; a fork's pull request has no
  write token and skips it); on a push to
  the default branch, `rco map --preload` with the store cached across
  runs. It fails only on exit 2 or 3, never on findings.
  With `--metrics`, the pull-request job also writes rco-metrics.json
  from `rco baseline --pr` and uploads the rco-report artifact.
- `--ci-tests`: `.github/workflows/rco-tests.yml`, a pytest job for pull
  requests, the merge queue and pushes to the default branch. It runs only
  the tests `rco tests` selects, and never reruns tests on a tree that
  already passed in the same environment (`rco tests --passed`,
  rco.ci.passed, rco.ci.env): a matrix of os and Python version, one
  record per leg. After the tests pass each leg saves
  `rco tests --record` as an artifact name, and each run
  reads the records of earlier green runs on its own sha, its first
  parent, the PR head (from the queue ref) and the PRs that a pushed
  commit came from. It works the same for squash, rebase and merge
  commits, with or without a merge queue.
- `--hooks`: a post-merge hook that runs `rco map --preload --name <branch>` in
  the background after every pull or merge, and always exits 0. An existing
  hook rco wrote (it carries HOOK_MARK) with the old update run line
  gets that one line rewritten; any other hook is left alone.
- `--agents`: one marked block (AGENT_BEGIN..AGENT_END) at the top of each
  agent instruction file, telling an agent to run `rco map --for` before it
  reads code. AGENTS.md is created if missing; CLAUDE.md, GEMINI.md and
  .github/copilot-instructions.md get the block only if they exist. This is
  the one place init edits a file that exists: only between the markers,
  plus one blank line after the block.
  It also writes the MCP client config `.mcp.json` (and `.cursor/mcp.json`
  when `.cursor/` exists), which starts `rco mcp`; an existing config is kept.

Outside those marked blocks, an existing file is never overwritten; the
report says it was kept. A hook
file is rco's only if it carries HOOK_MARK, and `--remove-hooks` deletes
only such a file. The output is the same bytes for the same repo and rco
version.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from rco import __version__
from rco.core import gitread, textio
from rco.core.canon import canonical_json
from rco.core.config import worktree_top
from rco.core.forest_model import estimate_tokens, token_method
from rco.core.output import Exit, UsageError, write_atomic

SCHEMA_INIT = "rco.init/1"
HOOK_MARK = "# rco: post-merge hook (rco init --hooks)"
WORKFLOW = ".github/workflows/rco.yml"
TESTS_WORKFLOW = ".github/workflows/rco-tests.yml"
CONFIG = "rco.toml"

AGENT_BEGIN = "<!-- rco:begin (rco init --agents) -->"
AGENT_END = "<!-- rco:end -->"
# No version in the block, so it stays byte-stable across rco releases.
AGENT_BLOCK = """\
## rco: look up the map before the code
- Run `rco map --preload` once per checkout.
- Find code: `rco map --for FILE...` (Markdown by default) before you read it, or `rco map --get NAME` (`--search REGEX`, `--list [KIND|PATH]`). Do not read files top to bottom; open only the part you looked up.
- If `built.behind` is not 0, run `rco map --preload` and map again; read files in `built.differs` directly.
- Get oriented: `rco tree --for PATH` for a module's public contracts; `rco forest` for the repo.
- Review a change: `rco diff BASE HEAD` for contract changes; `--stale-docs` lists docs naming a changed contract.
- Test a change: `pytest $(rco tests BASE HEAD --list)` instead of the full suite (`--worktree`: uncommitted edits).
- Plan fix: `rco touch SYMBOL...` (callers, files, tests) before a diff exists.
- Plan merges: `rco merge-check BRANCH --onto TARGET`; `--order B1 B2 ...` for the merge order of several branches.
- Doc sync: `rco map --doc-refs` for flags and commands the docs get wrong or leave out.
- Check for risky lines: `rco suspects` (`--diff`: only what a change adds).
- After a compaction, rerun `rco map --for FILE...` (Markdown by default) instead of rereading the files.
- Only when the task opens or updates a PR, paste one measured line into the PR body, copied from the command output, for example `rco: map 4.1k tok vs 38k (12 files) | tests 14/212 | merge-check 0 overlaps`. With no PR, or when the line would count 0 files, paste nothing.
"""
AGENTS_FILE = "AGENTS.md"
CLAUDE_IMPORT = "@AGENTS.md\n"  # an agent that reads CLAUDE.md skips AGENTS.md
AGENT_TARGETS = ((AGENTS_FILE, AGENT_BLOCK, True), ("CLAUDE.md", CLAUDE_IMPORT, False),
                 ("GEMINI.md", AGENT_BLOCK, False),
                 (".github/copilot-instructions.md", AGENT_BLOCK, False))
AIDER_CONF = ".aider.conf.yml"
CURSOR_ENV = ".cursor/environment.json"
MCP_CONFIG = ".mcp.json"  # project MCP servers: Claude Code and other clients
CURSOR_MCP = ".cursor/mcp.json"  # Cursor project MCP servers
SIZE_WARN = 16384  # devin injects the first 16 KiB; codex caps at 32 KiB

CONFIG_TEXT = """\
# rco settings (README "Storage backends" and "Module"). Everything is
# commented out, so the defaults apply until you edit a line.

# backend = "sqlite"            # or an installed rco.backends entry point
# [store]
# path = ".rco/rco.db"          # sqlite, relative to the working tree top

# [tests]
# ignore = ["docs/**"]          # changed paths no test reads
# [tests.env]                   # a pass record skips only in the same environment
# add = ["env:MY_FLAG"]         # components added to the defaults (cmd:, env:, file:)
# components = [...]            # or the whole list, replacing the defaults

# Modules (read from git at each commit). The first matching rule wins;
# manifests (package.json, Cargo.toml) and directories cover the rest.
# [[module]]
# id = "frontend"
# paths = ["web/**"]
"""

HOOK_TEXT = f"""\
#!/bin/sh
{HOOK_MARK}
# Keeps the local rco store current after a pull or merge. Never blocks git.
command -v rco >/dev/null 2>&1 || exit 0
branch=$(git symbolic-ref --short -q HEAD) || exit 0
(rco map --preload --name "$branch" >/dev/null 2>&1 &)
exit 0
"""

_CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1"
_PYTHON = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0"
_CACHE = "actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0"
_UPLOAD = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2"


def _metrics_steps() -> str:
    return f"""\
      - name: Token metrics
        if: ${{{{ !cancelled() && github.event_name == 'pull_request' }}}}
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          PR_NUMBER: ${{{{ github.event.pull_request.number }}}}
          PR_BASE: ${{{{ github.event.pull_request.base.sha }}}}
          PR_HEAD: ${{{{ github.event.pull_request.head.sha }}}}
        run: |
          set -u
          mkdir -p rco-report
          rco baseline --pr "$PR_NUMBER" --out rco-report/rco-metrics.json
      - uses: {_UPLOAD}
        if: ${{{{ !cancelled() && github.event_name == 'pull_request' }}}}
        with:
          name: rco-report
          path: rco-report/
          if-no-files-found: error
          retention-days: 14
"""


def workflow_text(default_branch: str, metrics: bool = False) -> str:
    metrics_steps = _metrics_steps() if metrics else ""
    return f"""\
# Written by rco init (rco {__version__}). Advisory: it fails only on
# exit 2 or 3 (usage or internal error), never on contract findings.
name: rco

"on":
  pull_request:
  push:
    branches:
      - {default_branch}

permissions:
  contents: read
  pull-requests: read
  checks: write

jobs:
  rco:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: {_CHECKOUT}
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: {_PYTHON}
        with:
          python-version: "3.12"
      - uses: {_CACHE}
        with:
          path: .rco
          key: rco-${{{{ github.ref_name }}}}-${{{{ github.sha }}}}
          restore-keys: |
            rco-${{{{ github.ref_name }}}}-
            rco-{default_branch}-
      - name: Install rco
        run: pip install "repo-context-optimizer=={__version__}"
      - name: Contract report
        if: github.event_name == 'pull_request'
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          EVENT_NAME: ${{{{ github.event_name }}}}
          PR_NUMBER: ${{{{ github.event.pull_request.number }}}}
          PR_BASE: ${{{{ github.event.pull_request.base.sha }}}}
          PR_BASE_REF: ${{{{ github.event.pull_request.base.ref }}}}
          PR_HEAD: ${{{{ github.event.pull_request.head.sha }}}}
        run: |
          set -u
          # the report goes to the job summary and, in the next step, to a
          # check run a bot can read through the API (a job summary it cannot)
          report="$RUNNER_TEMP/rco-report.md"
          : > "$report"
          trap 'cat "$report" >> "$GITHUB_STEP_SUMMARY"' EXIT
          base=$(git merge-base "$PR_BASE" "$PR_HEAD")
          worst=0
          run() {{
            code=0
            "$@" >> "$report" || code=$?
            if [ "$code" -ge 2 ]; then worst=$code; fi
          }}
          run rco diff "$base" "$PR_HEAD" --format markdown
          run rco tests "$base" "$PR_HEAD" --format markdown
          # the other open PRs into the same base, fetched as pr/N: text
          # conflicts onto the base and the contracts of this PR they use.
          # A failed listing or fetch is exit 3, never a quiet repo.
          pick='.[] | select(.base.ref == env.PR_BASE_REF) | .number'
          pulls=$(gh api --paginate "repos/$GITHUB_REPOSITORY/pulls?state=open&per_page=100" --jq "$pick") || {{
            echo "rco: listing open PRs failed" >&2; exit 3; }}
          refs=""
          for n in $pulls; do
            [ "$n" = "$PR_NUMBER" ] && continue
            git fetch -q --no-tags origin "+refs/pull/$n/head:refs/remotes/pr/$n" || {{
              echo "rco: fetching PR $n failed" >&2; exit 3; }}
            refs="$refs pr/$n"
          done
          if [ -n "$refs" ]; then
            # shellcheck disable=SC2086 # one ref per word
            run rco merge-check $refs --onto "$PR_BASE" --base "$base" --head "$PR_HEAD" --format markdown
          else
            echo "no other open PRs into $PR_BASE_REF: no merge-check." >> "$report"
          fi
          exit "$worst"
      - name: Report check run
        if: ${{{{ !cancelled() && github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository }}}}
        continue-on-error: true
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          PR_HEAD: ${{{{ github.event.pull_request.head.sha }}}}
        run: |
          set -u
          # advisory: a check run named "rco-report" with the report as its
          # summary (neutral, so it blocks nothing). A fork's read-only token
          # cannot create it; that run is skipped above.
          [ -s "$RUNNER_TEMP/rco-report.md" ] || exit 0
          python - "$RUNNER_TEMP/rco-report.md" <<'PY' | gh api "repos/$GITHUB_REPOSITORY/check-runs" --input - > /dev/null
          import json, os, sys
          text = open(sys.argv[1], encoding="utf-8").read()
          if len(text) > 60000:
              text = text[:60000] + " ... (report cut at 60000 characters)"
          print(json.dumps({{
              "name": "rco-report", "head_sha": os.environ["PR_HEAD"],
              "status": "completed", "conclusion": "neutral",
              "output": {{"title": "rco diff, tests and merge-check", "summary": text}},
          }}))
          PY
{metrics_steps}      - name: Update the store
        if: github.event_name == 'push'
        run: rco map --preload --name "${{{{ github.ref_name }}}}"
"""


def tests_workflow_text(default_branch: str) -> str:
    """The CI test job `rco init --ci-tests` writes (docs/guide/adopting-rco.md)."""
    return rf"""# Written by rco init --ci-tests (rco {__version__}). Runs only the tests
# `rco tests` selects, and never reruns tests on a tree that already passed
# in the same environment: same tree => no tests; changed since a green
# tree => only the tests for that diff; no green record found => the usual
# selection. Keyed on the git tree plus an environment digest (runtime,
# os/arch/libc, container image, resolved dependencies, the matrix leg; rco.toml
# [tests.env]), so squash, rebase and merge commits, a merge queue, and the
# push after a merge all work, and a pass on one matrix leg never skips
# another. Add versions to the matrix to test on more than one. Replace the
# pytest line for another runner.
name: rco-tests

"on":
  pull_request:
  merge_group:
  push:
    branches:
      - {default_branch}

permissions:
  contents: read
  actions: read
  pull-requests: read

jobs:
  tests:
    runs-on: ${{{{ matrix.os }}}}
    timeout-minutes: 30
    # To run in a container, pin the image by digest and uncomment this line
    # and RCO_CONTAINER_IMAGE below with the same value: the record then keys
    # on the image, so a base-image bump on the same tree runs again. In a
    # container without it, rco cannot name the image and runs every test.
    # container: IMAGE@sha256:DIGEST
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest]
        python-version: ["3.12"]
    env:
      # one record per leg: every matrix key is part of the environment digest
      RCO_TESTS_LEG: ${{{{ toJSON(matrix) }}}}
      # the job's container image, the same value as container: above
      # RCO_CONTAINER_IMAGE: IMAGE@sha256:DIGEST
    defaults:
      run:
        shell: bash
    steps:
      - uses: {_CHECKOUT}
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: {_PYTHON}
        with:
          python-version: ${{{{ matrix.python-version }}}}
      - name: Install rco, pytest and the project
        run: |
          pip install "repo-context-optimizer=={__version__}" pytest
          if [ -f requirements.txt ]; then pip install -r requirements.txt; fi
          if [ -f pyproject.toml ] || [ -f setup.py ]; then pip install -e .; fi
      - name: Find trees already tested green
        id: passed
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          EVENT_NAME: ${{{{ github.event_name }}}}
          PR_HEAD: ${{{{ github.event.pull_request.head.sha }}}}
          MQ_HEAD_REF: ${{{{ github.event.merge_group.head_ref }}}}
        run: |
          set -u
          # candidates: this sha (a rerun, or the queue commit that became
          # this push), its first parent, the PR head, the PRs a pushed
          # commit came from. Any failure only means fewer records.
          heads="$(git rev-parse HEAD) $(git rev-parse -q --verify HEAD^1 || true)"
          case "$EVENT_NAME" in
            pull_request) heads="$heads $PR_HEAD" ;;
            merge_group)
              # the PR head: the queue commit's second parent (merge method),
              # or the PR number in gh-readonly-queue/<base>/pr-<n>-<base sha>
              heads="$heads $(git rev-parse -q --verify HEAD^2 || true)"
              pr=$(printf '%s\n' "$MQ_HEAD_REF" | sed -n 's|.*/pr-\([0-9][0-9]*\)-[0-9a-f]*$|\1|p')
              if [ -n "$pr" ]; then
                heads="$heads $(gh api "repos/$GITHUB_REPOSITORY/pulls/$pr" --jq .head.sha 2>/dev/null || true)"
              fi ;;
            push) heads="$heads $(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/pulls" \
                    --jq '.[].head.sha' 2>/dev/null || true)" ;;
          esac
          records=""
          for h in $(printf '%s\n' $heads | sort -u); do
            git fetch -q --no-tags origin "$h" 2>/dev/null || true
            ids=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/rco-tests.yml/runs?head_sha=$h&status=success&per_page=5" \
              --jq '.workflow_runs[].id' 2>/dev/null) || continue
            for id in $ids; do
              records="$records $(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/artifacts" \
                --jq '.artifacts[] | select(.expired | not) | .name | select(startswith("rco-passed-"))' \
                2>/dev/null | tr '\n' ' ')"
            done
          done
          echo "records=$records" >> "$GITHUB_OUTPUT"
          echo "green records: ${{records:-none}}"
      - name: Run the tests rco tests selects
        env:
          EVENT_NAME: ${{{{ github.event_name }}}}
          PUSH_BEFORE: ${{{{ github.event.before }}}}
          MQ_BASE: ${{{{ github.event.merge_group.base_sha }}}}
          RECORDS: ${{{{ steps.passed.outputs.records }}}}
        run: |
          set -eu
          base=$(git rev-parse -q --verify HEAD^1 || true)
          case "$EVENT_NAME" in
            merge_group) base="$MQ_BASE" ;;
            push) if git cat-file -e "$PUSH_BEFORE^{{commit}}" 2>/dev/null; then base="$PUSH_BEFORE"; fi ;;
          esac
          if [ -z "$base" ]; then python -m pytest; exit; fi  # a root commit: every test
          # --cautious: this job is the only test run and records the tree green,
          # so it widens wherever rco is unsure (docs/guide/test-selection.md)
          set -- tests "$base" HEAD --cautious
          for r in $RECORDS; do set -- "$@" --passed "$r"; done
          # one rco tests call (one environment detection): the json gives the
          # summary and the selection
          rco "$@" --format json > "$RUNNER_TEMP/rco-tests.json"
          python - "$RUNNER_TEMP/rco-tests.json" >> "$GITHUB_STEP_SUMMARY" <<'PY'
          import json, sys
          d = json.load(open(sys.argv[1]))
          p = d.get("passed") or {{}}
          print("rco tests %s..%s: select %s, %d test nodes; pass record: %s" % (
              d["base"][:12], d["head"][:12], d["select"], len(d["nodes"]), p.get("mode", "none")))
          for r in d["reasons"]:
              print("- run all: " + r)
          PY
          # run nothing only when rco says select none. A selection with no test
          # node (a class attribute or a pytestmark changed) runs its test files,
          # and a selection with neither runs every test: an empty list never
          # records a tree green on tests that did not run (card 1419)
          selected=$(python - "$RUNNER_TEMP/rco-tests.json" <<'PY'
          import json, sys
          d = json.load(open(sys.argv[1]))
          if d["select"] == "none":
              pass
          elif d["nodes"]:
              print("\n".join(d["nodes"]))
          elif d["tests"]:
              print("\n".join(d["tests"]))
          else:
              print("ALL")
          PY
          )
          if [ -z "$(printf '%s' "$selected" | tr -d '[:space:]')" ]; then
            echo "rco tests: no tests to run"
          elif [ "$selected" = "ALL" ]; then
            python -m pytest
          else
            # shellcheck disable=SC2086 # one test node per word
            python -m pytest $selected
          fi
      - name: Record the tree that passed
        id: record
        run: |
          # detected once, after the tests: the environment they finished in
          # --cautious: the selection above ran with it, a full-strength pass
          rco tests --record --cautious --format markdown > "$RUNNER_TEMP/rco-passed.txt"
          echo "name=$(cat "$RUNNER_TEMP/rco-passed.txt")" >> "$GITHUB_OUTPUT"
      - uses: {_UPLOAD}
        with:
          name: ${{{{ steps.record.outputs.name }}}}
          path: ${{{{ runner.temp }}}}/rco-passed.txt
          retention-days: 30
"""


@dataclass(frozen=True, slots=True)
class Step:
    path: str
    action: str  # "wrote", "kept", "removed", "absent", "added", "updated"
    detail: str = ""


@dataclass(frozen=True)
class InitReport:
    steps: tuple[Step, ...]
    agents_tokens: int | None = None
    agents_tokenizer: str | None = None

    def to_obj(self) -> dict:
        obj: dict = {"schema": SCHEMA_INIT,
                     "steps": [{"path": s.path, "action": s.action, "detail": s.detail}
                               for s in self.steps]}
        if self.agents_tokens is not None:
            obj["agents_tokens"] = self.agents_tokens
            obj["agents_tokenizer"] = self.agents_tokenizer
        return obj

    def to_markdown(self) -> str:
        out = ["# rco init", ""]
        out += [f"- {s.action} `{s.path}`" + (f": {s.detail}" if s.detail else "")
                for s in self.steps]
        if self.agents_tokens is not None:
            out += ["", f"agents block: {self.agents_tokens} tokens ({self.agents_tokenizer})"]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def config_text(paths: list[str] | tuple[str, ...]) -> str:
    """CONFIG_TEXT plus the [tests.env] defaults for the languages tested in paths
    (rco.ci.env), commented out like every other setting."""
    from rco.ci.env import default_components
    lines = "".join(f"#   {json.dumps(c)},\n" for c in default_components(paths))
    return CONFIG_TEXT.replace(
        "# components = [...]            # or the whole list, replacing the defaults\n",
        "# components = [               # or the whole list, replacing the defaults, which here are:\n"
        + lines + "# ]\n")


def _head_paths(top: Path) -> list[str]:
    try:
        return [e.path for e in gitread.ls_tree(top, gitread.resolve(top, "HEAD"))]
    except UsageError:
        return []  # no commit yet


def _write_new(top: Path, rel: str, text: str, mode: int | None = None) -> Step:
    p = top / rel
    if p.exists():
        return Step(rel, "kept", "exists; not overwritten")
    p.parent.mkdir(parents=True, exist_ok=True)
    textio.Output.write_file(p, text)
    if mode is not None:
        os.chmod(p, mode)
    return Step(rel, "wrote")


def agent_block(body: str, nl: str = "\n") -> str:
    """The marked block for one file, with that file's line ending."""
    return nl.join([AGENT_BEGIN, *body.splitlines(), AGENT_END]) + nl


def _frontmatter_end(text: str) -> int:
    """Index just past a leading --- frontmatter, or 0 when there is none."""
    first = text.split("\n", 1)[0].rstrip("\r")
    if first != "---" or "\n" not in text:
        return 0
    pos = text.index("\n") + 1
    while pos < len(text):
        nxt = text.find("\n", pos)
        end = len(text) if nxt < 0 else nxt + 1
        if text[pos:end].rstrip("\r\n") == "---":
            return end
        pos = end
    return 0  # unterminated: treat as plain text


def _upsert_block(top: Path, rel: str, body: str, create: bool,
                  seen: dict[Path, str] | None = None) -> Step:
    """Add the marked block at the top of rel, or bring an existing block up to date.

    A symlink is written through to its real file, and a real file reached twice in one run
    (CLAUDE.md linked to AGENTS.md) is edited once; seen maps real paths to the name that did it.
    """
    link = top / rel
    p = link.resolve()
    if seen is not None:
        if p in seen:
            return Step(rel, "kept", f"same file as {seen[p]}")
        seen[p] = rel
    if not p.exists():
        if not create:
            return Step(rel, "absent")
        p.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(p, textio.encode_outside(agent_block(body)))
        return Step(rel, "wrote")
    mode = stat.S_IMODE(p.stat().st_mode)
    try:
        with open(p, encoding="utf-8", newline="") as f:
            text = f.read()
    except UnicodeDecodeError:
        return Step(rel, "kept", "not UTF-8; convert it to UTF-8 or add the block by hand")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text[len(bom):]
    nl = "\r\n" if "\r\n" in text else "\n"
    block = agent_block(body, nl)
    begin = text.find(AGENT_BEGIN)
    if begin >= 0:
        end = text.find(AGENT_END, begin)
        if end < 0:
            return Step(rel, "kept", "unterminated rco block")
        end += len(AGENT_END)
        if text.startswith(nl, end):
            end += len(nl)
        if text[begin:end] == block:
            return Step(rel, "kept", "current")
        new, action = text[:begin] + block + text[end:], "updated"
    else:
        at = _frontmatter_end(text)
        new, action = text[:at] + block + nl + text[at:], "added"
    write_atomic(p, textio.encode_outside(bom + new), mode)
    return Step(rel, action)


def _size_warning(top: Path, step: Step) -> Step:
    p = top / step.path
    n = p.stat().st_size if p.is_file() else 0
    if n <= SIZE_WARN or step.detail.startswith("same file as"):
        return step
    warn = f"warning: {n} bytes; devin injects the first 16 KiB, codex caps at 32 KiB"
    return Step(step.path, step.action, f"{step.detail}; {warn}" if step.detail else warn)


# the run line an older `rco init --hooks` wrote (before card 1403), and its current form
_OLD_HOOK_RUN = '(rco update --name "$branch" >/dev/null 2>&1 &)'
_HOOK_RUN = '(rco map --preload --name "$branch" >/dev/null 2>&1 &)'


def _refresh_hook(hook: Path, rel: str) -> Step:
    """An existing post-merge hook. Only rco's own hook (it carries HOOK_MARK) is changed, and
    only its old run line: the update command an older init ran is gone, so that line would
    do nothing."""
    text = textio.decode_outside(textio.read_outside(hook))
    if HOOK_MARK not in text:
        return Step(rel, "kept", "another post-merge hook exists; add `rco map --preload` to it by hand")
    if _OLD_HOOK_RUN not in text:
        return Step(rel, "kept", "already rco's")
    hook.write_bytes(hook.read_bytes().replace(textio.key_bytes(_OLD_HOOK_RUN), textio.key_bytes(_HOOK_RUN)))
    return Step(rel, "updated", "rco's hook now runs `rco map --preload`")


def mcp_config_text() -> str:
    """Client config that starts `rco mcp` as a stdio MCP server."""
    cfg = {"mcpServers": {"rco": {"command": "rco", "args": ["mcp"]}}}
    return textio.decode_outside(canonical_json(cfg)) + "\n"


def cursor_install_line() -> str:
    return f"pip install repo-context-optimizer=={__version__} && rco map --preload"


def _agent_steps(top: Path) -> list[Step]:
    seen: dict[Path, str] = {}
    steps = [_size_warning(top, _upsert_block(top, rel, body, create, seen))
             for rel, body, create in AGENT_TARGETS]
    aider = top / AIDER_CONF
    if aider.is_file() and AGENTS_FILE not in textio.decode_outside(textio.read_outside(aider)):
        steps.append(Step(AIDER_CONF, "kept", f"add `read: [{AGENTS_FILE}]` by hand"))
    env = top / CURSOR_ENV
    if env.exists():
        steps.append(Step(CURSOR_ENV, "kept", f"exists; install line: {cursor_install_line()}"))
    elif env.parent.is_dir():
        write_atomic(env, canonical_json({"install": cursor_install_line()}) + b"\n")
        steps.append(Step(CURSOR_ENV, "wrote"))
    steps.append(_write_new(top, MCP_CONFIG, mcp_config_text()))
    if env.parent.is_dir():
        steps.append(_write_new(top, CURSOR_MCP, mcp_config_text()))
    return steps


def hooks_dir(repo: Path, top: Path) -> Path:
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"],
                       capture_output=True)
    if p.returncode != 0:
        raise UsageError(f"not a git repository: {repo}")
    d = Path(textio.decode_outside(p.stdout).strip())
    return d if d.is_absolute() else (top / d)


def _rel(p: Path, top: Path) -> str:
    try:
        return p.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def init(repo: Path, config: bool = True, ci: bool = True, hooks: bool = False,
         remove_hooks: bool = False, metrics: bool = False,
         agents: bool = False, ci_tests: bool = False) -> InitReport:
    top = worktree_top(repo)
    steps: list[Step] = []
    if config:
        steps.append(_write_new(top, CONFIG, config_text(_head_paths(top))))
    if ci:
        try:
            branch = gitread.default_branch(top).removeprefix("origin/")
        except UsageError:
            branch = "main"
        steps.append(_write_new(top, WORKFLOW, workflow_text(branch, metrics=metrics)))
    if ci_tests:
        try:
            branch = gitread.default_branch(top).removeprefix("origin/")
        except UsageError:
            branch = "main"
        steps.append(_write_new(top, TESTS_WORKFLOW, tests_workflow_text(branch)))
    hook = hooks_dir(repo, top) / "post-merge"
    if hooks:
        if hook.exists():
            steps.append(_refresh_hook(hook, _rel(hook, top)))
        else:
            hook.parent.mkdir(parents=True, exist_ok=True)
            textio.Output.write_file(hook, HOOK_TEXT)
            os.chmod(hook, 0o755)
            steps.append(Step(_rel(hook, top), "wrote"))
    if remove_hooks:
        if not hook.exists():
            steps.append(Step(_rel(hook, top), "absent"))
        elif HOOK_MARK in textio.decode_outside(textio.read_outside(hook)):
            hook.unlink()
            steps.append(Step(_rel(hook, top), "removed"))
        else:
            steps.append(Step(_rel(hook, top), "kept", "not rco's; left alone"))
    if agents:
        steps += _agent_steps(top)
        return InitReport(tuple(steps),
                          estimate_tokens(agent_block(AGENT_BLOCK)),
                          token_method())
    return InitReport(tuple(steps))
