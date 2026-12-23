# Cloud agents and rco

A cloud agent starts from a fresh checkout every time: no `.rco/` store, no
installed tools, and only the files you committed. This guide says what to
commit so that such an agent can run `rco map --for FILE...` before it reads
code.

**Measured benefit: unmeasured.** Nothing here claims a saving. The method
for finding out is in [`docs/baseline/cloud-ab.md`](../baseline/cloud-ab.md).
The office's own desk numbers there are not a cloud-agent result.

## What to commit

| file | what it does |
|---|---|
| `AGENTS.md` | the instruction file most agents read; carries the rco block |
| `CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md` | for agents that read their own file; each gets the block, or `@AGENTS.md` for `CLAUDE.md` |
| `.cursor/environment.json` | Cursor cloud agents: the setup command that installs rco and builds the store |

`rco init --agents` writes the first group and, when `.cursor/` exists,
the Cursor file. It edits only between its markers, is safe to rerun, and
keeps a symlinked `CLAUDE.md` or `AGENTS.md` as a link.

## The block

[`examples/AGENTS.rco.md`](examples/AGENTS.rco.md) is exactly what
`rco init --agents` writes. It is under 1.5 KiB and carries no version. When a
release changes it, rerun `rco init --agents` and the block is replaced
(`updated`).

```markdown
<!-- rco:begin (rco init --agents) -->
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
<!-- rco:end -->
```

Size caps matter: Codex reads at most 32 KiB of project instructions and
Devin injects the first 16 KiB. `rco init --agents` warns when a file is over
16 KiB; put the block first, and it is always inside both caps.

## Setup hook per platform

| platform | setup | instruction file |
|---|---|---|
| Cursor cloud agents | `install` in `.cursor/environment.json` (below) | `AGENTS.md` |
| Codex | the environment's setup script runs the install line | `AGENTS.md` |
| Devin | the machine setup runs the install line | `AGENTS.md` |
| Claude Code | a setup step in the session or a SessionStart hook | `CLAUDE.md` (imports `@AGENTS.md`) |
| Gemini CLI | the session's shell runs the install line | `GEMINI.md` |
| GitHub Copilot agent | a `copilot-setup-steps` workflow runs the install line | `.github/copilot-instructions.md` |
| Aider | add `read: [AGENTS.md]` to `.aider.conf.yml` by hand | `AGENTS.md` |

The install line is the same everywhere:

```sh
pip install repo-context-optimizer==0.3.10 && rco map --preload
```

`rco map --preload` builds the store at `.rco/rco.db`, which is local to the
checkout and never committed. rco adds `.rco/` to `.git/info/exclude`, so
nothing needs to go in `.gitignore`.

### Cursor

Cursor runs `install` once per Build, in the background, and it must be
idempotent; `pip install` and `rco map --preload` both are. Commit
[`examples/cursor-environment.json`](examples/cursor-environment.json):

```json
{"install":"pip install repo-context-optimizer==0.3.10 && rco map --preload"}
```

Cursor reads `.cursor/environment.json` only when no saved environment
overrides it, and not on self-hosted machines. The file takes `install`,
`start` and `terminals`; rco needs only `install`.

## Freshness

An agent that starts from a Build may hold a store older than the commit it
checked out. The map's `built` fields say how many commits behind HEAD it
is (`behind`) and which files changed since (`differs`); the block tells the
agent to run `rco map --preload` and read those files directly.

## Not covered

This guide does not decide whether to use cloud agents, and it makes no
claim about token or time savings.
