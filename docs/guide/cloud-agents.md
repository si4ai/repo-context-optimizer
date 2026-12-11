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
- Before you read code, run `rco map --for FILE... --format markdown` for the files you will touch. Markdown is smaller than JSON for a full report (no repeated keys, quotes or escaping).
- Do not read a source file top to bottom: `parts` has each `--for` file's nodes and what `changed` against `base`. Open the file only to edit at the part you looked up.
- For one field, parse the JSON (the default): `rco tests BASE HEAD --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["select"])'`. Look up a name with `rco map --get NAME` (a list; `--search REGEX` and `--list [KIND|PATH]` too). Open a raw file only when the map does not answer.
- If `built.behind` is not 0, run `rco map --preload` and map again; read any file in `built.differs` directly. If `built.source` is `worktree`, the map already has those uncommitted edits.
- To test a change, run `pytest $(rco tests BASE HEAD --list)` instead of the full suite.
- After a compaction, rerun `rco map --for FILE... --format markdown` instead of rereading the files.
- Paste one measured line into the PR body, copied from the command output, for example `rco: map 4.1k tok vs 38k (12 files) | tests 14/212 | merge-check 0 overlaps`.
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
pip install repo-context-optimizer==0.2.4 && rco map --preload
```

`rco map --preload` builds the store at `.rco/rco.db`, which is local to the
checkout and never committed. rco adds `.rco/` to `.git/info/exclude`, so
nothing needs to go in `.gitignore`.

### Cursor

Cursor runs `install` once per Build, in the background, and it must be
idempotent; `pip install` and `rco map --preload` both are. Commit
[`examples/cursor-environment.json`](examples/cursor-environment.json):

```json
{"install":"pip install repo-context-optimizer==0.2.4 && rco map --preload"}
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
