# Just works

The default in 0.2.1:

```
pip install repo-context-optimizer   # installs the `rco` command
cd any-git-repo
rco map                    # SHA=HEAD, JSON; no --for: whole-repo Forest and every stored Tree
rco map --for src/cli.py   # owner + one-hop Forest entries, Trees of imported files;
                           # one "nothing to add" note when nothing worth outlining is imported
rco diff                   # BASE=merge-base(default branch, HEAD); HEAD=HEAD
```

Does it help on your repo? One command, no setup, no agent, and it edits no file:

```
pip install "repo-context-optimizer[tokens]"   # adds tiktoken for real token counts
cd your-repo
rco baseline               # per-commit estimate for your last 10 code commits
rco baseline --grep        # the same commits, estimated for grep plus ctags
```

It prints JSON per commit (`commits[]` by sha) and a summary, with its method and limits. It is an estimate, not a measurement of an agent; compare it with the `--grep` output to see where rco does not win. With `.rco/` present it appends its one line to the [events log](output-contract.md#events-log), like every rco run; without `.rco/` nothing is written. See [`rco baseline`](../commands.md#rco-baseline---last-n---since-date---pr-n---grep---max-files-n---tasks).

`rco map` has no size cap. `--for` is optional. These defaults match the [Commands](../commands.md) section.

Zero config is the goal: the SQLite backend is the default, with no `rco.toml` required. Cache lives in SQLite under `.rco/`, which rco adds to `.git/info/exclude`, never to `.gitignore`. Modules are detected automatically. Parsers for Python, SQL, JavaScript and TypeScript, Go, Rust, Java, C#, Kotlin, PHP, Ruby, Swift, CSS, shell, and PowerShell come bundled. An unknown language falls back to a file outline instead of an error. No LLM, keys, or network are required.

`rco.toml`, other backends, adapters, and MCP are all opt-in. If a configured backend is not installed, rco exits 2 and names it; it never silently switches to another store.

## Acceptance tests (zero-config goal)

| Repo | Expected behavior |
|---|---|
| Small Python repo | Modules detected from the package layout; Trees extracted; `rco map` and `rco diff` run with the defaults above. |
| Polyglot repo | Bundled parsers used where available; unknown languages fall back to a file outline, not an error. |
| Large monorepo | `rco map --preload` re-extracts only modules whose tree ids changed. Cost and hit rate are Phase 0 measurements. |
| Repo with submodules | Submodules are skipped, with a note in the output. |
| LFS repo | LFS pointer files are treated as opaque: not fetched, not parsed as the real blob. |
| Empty repo | Empty map and tree, exit 0, including a repo with no commits. |
