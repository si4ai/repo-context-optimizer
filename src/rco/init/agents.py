"""Agent instruction files and MCP configuration written by rco init."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from rco import __version__
from rco.core import textio
from rco.core.canon import canonical_json
from rco.core.output import write_atomic
from rco.init.report import Step, _write_new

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
