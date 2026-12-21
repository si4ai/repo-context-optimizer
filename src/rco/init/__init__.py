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

from rco.init.agents import (
    AGENTS_FILE,
    AGENT_BEGIN,
    AGENT_BLOCK,
    AGENT_END,
    AGENT_TARGETS,
    AIDER_CONF,
    CLAUDE_IMPORT,
    CURSOR_ENV,
    CURSOR_MCP,
    MCP_CONFIG,
    SIZE_WARN,
    _agent_steps,
    _frontmatter_end,
    _size_warning,
    _upsert_block,
    agent_block,
    cursor_install_line,
    mcp_config_text,
)
from rco.init.report import InitReport, SCHEMA_INIT, Step, _write_new
from rco.init.apply import (
    CONFIG,
    CONFIG_TEXT,
    HOOK_MARK,
    HOOK_TEXT,
    _HOOK_RUN,
    _OLD_HOOK_RUN,
    _head_paths,
    _refresh_hook,
    _rel,
    config_text,
    hooks_dir,
    init,
)
from rco.init.workflows import (
    TESTS_WORKFLOW,
    WORKFLOW,
    _CACHE,
    _CHECKOUT,
    _PYTHON,
    _UPLOAD,
    _metrics_steps,
    tests_workflow_text,
    workflow_text,
)

__all__ = [
    "AGENTS_FILE",
    "AGENT_BEGIN",
    "AGENT_BLOCK",
    "AGENT_END",
    "AGENT_TARGETS",
    "AIDER_CONF",
    "CLAUDE_IMPORT",
    "CONFIG",
    "CONFIG_TEXT",
    "CURSOR_ENV",
    "CURSOR_MCP",
    "HOOK_MARK",
    "HOOK_TEXT",
    "InitReport",
    "MCP_CONFIG",
    "SCHEMA_INIT",
    "SIZE_WARN",
    "Step",
    "TESTS_WORKFLOW",
    "WORKFLOW",
    "agent_block",
    "config_text",
    "cursor_install_line",
    "hooks_dir",
    "init",
    "mcp_config_text",
    "tests_workflow_text",
    "workflow_text",
]
