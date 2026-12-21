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
