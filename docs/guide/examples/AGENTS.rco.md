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
