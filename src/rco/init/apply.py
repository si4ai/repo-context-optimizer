"""Repository config, git hook setup, and init() entrypoint."""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from rco.core import gitread, textio
from rco.core.config import worktree_top
from rco.core.forest_model import estimate_tokens, token_method
from rco.core.output import UsageError, write_atomic
from rco.init.agents import AGENT_BLOCK, _agent_steps, agent_block
from rco.init.report import InitReport, Step, _write_new
from rco.init.workflows import TESTS_WORKFLOW, WORKFLOW, tests_workflow_text, workflow_text

HOOK_MARK = "# rco: post-merge hook (rco init --hooks)"
CONFIG = "rco.toml"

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

# Tunable filters (docs/design/filters.md). Defaults to recall (threshold 0.30):
# agent discovery prefers false positives over false negatives, so defaults
# keep recall high. Use balanced (0.50) for f1 scoring or precision (0.70) for ci gates.
# [output]
# max_tokens = 0             # token ceiling for rco map and rco diff; 0 or unset means no cap

# [filters]
# preset = "recall"             # recall | balanced | precision
# threshold = 0.30              # optional global override in [0.0, 1.0]
# [filters.thresholds]          # optional per-class overrides
# "xcut.authn" = 0.25
# [concepts]                    # inherits [filters]; override for concept scoring
# preset = "recall"
# [concepts.thresholds]
# "cs.ml" = 0.45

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

