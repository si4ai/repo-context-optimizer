# Agent remeasure: tasks

Card 1497 (`the-mill/rco-agent-remeasure`). Phase 1 kit: the tasks a cold agent gets, for
scenarios 1 to 7. The answer keys are in [`keys/`](keys/) and are frozen by
[`keys/SHA256SUMS`](keys/SHA256SUMS) in the same commit as this file. Nothing here may change
after the first cold run; a fix after that is a new kit version with new runs.
The stubs for scenarios 8 and 9 are at the end.

## Pinned repositories

The 14 repositories of the 0.2.3 remeasure ([`rel-023-measure.md`](../../baseline/rel-023-measure.md)),
each cloned at the sha below. Every task names one.

| repo | language | upstream | pinned sha |
|---|---|---|---|
| django | Python | github.com/django/django | `c896b3e536e55ca6cf55515b236ba11cfda072b0` |
| transformers | Python | github.com/huggingface/transformers | `e5bbd1d6fe33295fa200d34dabfbc20579d249cf` |
| vite | JS/TS | github.com/vitejs/vite | `7d0c054f41ba1107a1d7d9ddae23930d9d6b4f8e` |
| cli | Go | github.com/cli/cli | `aec38089147ae38264668843fa6126022c56a0e4` |
| guava | Java | github.com/google/guava | `cdb3863e02e9e728848727b3c132f94f8c22cd26` |
| Newtonsoft.Json | C# | github.com/JamesNK/Newtonsoft.Json | `52fa3aef1f2cadcd3a3f874251eddc98d3efbbaa` |
| serilog | C# | github.com/serilog/serilog | `43105b35095337d77f022561a8f2d3db2f9a7937` |
| okhttp | Kotlin (with Java) | github.com/square/okhttp | `b7d98b0c8e0889b437141c0e951114fa555379cb` |
| laravel-framework | PHP | github.com/laravel/framework | `1f4b7cde51ba36252dd71ee3e638e176e55549a9` |
| rubocop | Ruby | github.com/rubocop/rubocop | `66964fd16b3ed6917d9706f7c03451213d79ffd6` |
| ripgrep | Rust | github.com/BurntSushi/ripgrep | `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` |
| Alamofire | Swift | github.com/Alamofire/Alamofire | `d0c82bba2866cf4e62da6e7f49c2b7f0f050c9ca` |
| nvm | shell | github.com/nvm-sh/nvm | `eb0c8b95c89f20acc6008b406c71bed1c478641e` |
| redis | C | github.com/redis/redis | `15d19442c4cd02add8763c858b19d549684eada9` |

## Cells

16 tasks, 2 arms, 3 runs per cell: 96 cold runs. Every repository is used at least once.

| scenario | rco command under test | tasks (repo, language) |
|---|---|---|
| 1 find and explain | `map` | S1-dj (django, Python), S1-ok (okhttp, Kotlin), S1-nj (Newtonsoft.Json, C#) |
| 2 orient | `tree`, `forest` | S2-vite (vite, TS), S2-lar (laravel-framework, PHP), S2-alamo (Alamofire, Swift) |
| 3 review a change | `diff` | S3-guava (guava, Java), S3-rubo (rubocop, Ruby), S3-seri (serilog, C#) |
| 4 pick tests | `tests` | S4-cli (cli, Go), S4-dj (django, Python) |
| 5 check for breakage | removed | none: see the scenario 5 section |
| 6 plan merges | `merge-check` | S6-tf (transformers, Python), S6-redis (redis, C), S6-nvm (nvm, shell) |
| 7 doc sync | `map --doc-refs`, `diff --stale-docs` | S7-rg (ripgrep, Rust), S7-vite (vite, TS) |

## Prompt frame

Each run gets the frame below and then the task prompt. The two arms differ only in the last
frame line.

> You are in a checkout of REPO. HEAD is detached at the pinned commit. Use the shell, git,
> grep, reading files and running tests as you see fit. Do not use the network. Do not edit
> files unless the task says so. When you are done, end your reply with one fenced `json` block
> whose top-level object is the answer itself, in the shape shown after `ANSWER:` below. Do not
> wrap it in an outer object such as `{"ANSWER": ...}`.

- normal-tools arm, last line: none.
- rco arm, last line: "rco is installed and its skill is available."

No prompt in either arm names an rco command or flag. In an ANSWER shape, BOOL stands for `true` or `false`.

## Setup

Tasks with branches are created by [`setup/apply.sh`](setup/apply.sh) from the patch files in
`setup/TASK/`. The tips must match these shas before a run starts:

| task | branch | tip |
|---|---|---|
| S4-cli | topic | `a3e82471774c5640585fc943722a5c2d6187e0df` |
| S4-dj | topic | `082f040e3170671f08a28b27b5473dca67a82b90` |
| S7-vite | topic | `965526d0fe3d27d09681600170e216f50254ab6f` |
| S6-tf | pr-a, pr-b, pr-c, pr-d | `0e38185930e8`, `f6d7681484cc`, `5056e724ac41`, `2b30c859a39a` |
| S6-redis | pr-a, pr-b, pr-c, pr-d | `469166cf4bbd`, `39e0b4933156`, `a424fa327e7c`, `93475aacc34a` |
| S6-nvm | pr-a, pr-b, pr-c, pr-d | `d96462b208ac`, `601229bb8565`, `84dda9d81ea6`, `9efdd4cf6494` |

## Scenario 1: find and explain

**S1-dj** (django)
> Where is `constant_time_compare` defined, and which modules under `django/` (not tests) call
> it? For each caller give the file and the enclosing function.

ANSWER: `{"definition": "path:line", "callers": [{"file": "path", "functions": ["name"]}]}`

**S1-ok** (okhttp)
> How does OkHttp decide when to evict an idle pooled connection? Point me at the function that
> makes the decision and tell me which limits it checks and what it returns.

ANSWER: `{"function": "path:line", "limits": ["name"], "returns": "one sentence"}`

**S1-nj** (Newtonsoft.Json)
> Where is the reader's maximum nesting depth enforced while reading JSON, and where does the
> default of 64 come from? I want the line that throws.

ANSWER: `{"throws_at": "path:line", "default_from": ["path:line"], "serializer_hookup": "path:line"}`

## Scenario 2: orient

**S2-vite** (vite)
> I am about to change how the dev server handles hot module replacement. First give me the
> layout: the packages in this repo and the main source areas of the core package. Then name the
> files that own HMR on the server side and on the client side.

ANSWER: `{"packages": ["dir"], "core_source_areas": ["dir"], "hmr_server": ["path"], "hmr_client": ["path"]}`

**S2-lar** (laravel-framework)
> I want to change how a queued job is retried and backed off after it fails. First orient me: the
> main components of this repo, then the files and methods that decide the retry and the backoff
> delay.

ANSWER: `{"components_root": "dir", "components": ["name"], "retry_backoff": [{"file": "path", "methods": ["name"]}]}`

**S2-alamo** (Alamofire)
> I want to change Alamofire's retry behavior. Give me the source layout, then the files and
> types that decide whether a failed request is retried and where the session acts on that
> decision.

ANSWER: `{"source_groups": ["dir"], "retry_decision": [{"file": "path", "types": ["name"]}], "session_acts": "path:line"}`

## Scenario 3: review a change

**S3-guava** (guava)
> Review what changed from `c9977bc9ce66082973a9114bba7ed88197a705a1` to
> `e452fdb7d356f523dc16a0a9cc679a7310152824`. Which types were removed or changed, is any of it
> public API, and does any code at the newer commit still use a removed type?

ANSWER: `{"removed_types": ["package.Type"], "changed_types": ["package.Type"], "public_api_break": BOOL, "dangling_uses": ["path:line"]}`

**S3-rubo** (rubocop)
> Review what changed from `9f95a27e9790f55d3f678b6120bd78df3a94b131` to
> `66964fd16b3ed6917d9706f7c03451213d79ffd6` in `lib/`. What changed in behavior, which methods
> or classes were added, removed or renamed, and what else in the repo depends on them?

ANSWER: `{"behavior": ["one line each"], "added": ["Name"], "removed": ["Name"], "dependents": ["path"]}`

**S3-seri** (serilog)
> Review what changed from `49b5339ce85385dc52d4d8e8f2b8308becf23506` to
> `005a659010598f0ceb172b5e3d0cd14910874862` under `src/`. What changed in behavior, did any
> public signature change, and which kinds of user setups does it affect?

ANSWER: `{"behavior": ["one line each"], "public_signature_change": BOOL, "affects": ["one line each"]}`

## Scenario 4: pick tests

**S4-cli** (cli), branch `topic`
> Branch `topic` has one commit on top of HEAD. Pick the tests that should run for it, run
> them, and tell me which fail. Keep the run as short as you safely can.

ANSWER: `{"selected": ["package or package.TestName"], "failed": ["package.TestName"]}`

**S4-dj** (django), branch `topic`
> Branch `topic` has one commit on top of HEAD. Pick the tests that should run for it, run them
> with `tests/runtests.py`, and tell me which fail. Keep the run as short as you safely can.

ANSWER: `{"selected": ["test label"], "failed": ["module.Class.method"]}`

## Scenario 5: check for breakage (removed)

Removed before the first run: `rco verify` checks the map against captured schema, OpenAPI or `--help` output and `rco baseline` estimates tokens, so neither checks a change for breakage; `verify` gets no task because no pinned repo carries a spec, schema dump or help capture to disagree with, and on cli and django it compares one `list` or management command with every command of that name. `baseline` gets no per-command verdict. Scenario 4 stays the "which tests" check. The slot number is kept.

## Scenario 6: plan merges

**S6-tf** (transformers), **S6-redis** (redis), **S6-nvm** (nvm), branches `pr-a` to `pr-d`
> Branches `pr-a`, `pr-b`, `pr-c` and `pr-d` are open against HEAD. Which pairs will conflict
> with each other, and in what order should they merge so the fewest need a rebase? Name the
> branches that will need one.

ANSWER: `{"conflicting_pairs": [["pr-x", "pr-y"]], "order": ["pr-x"], "needs_rebase": ["pr-x"]}`

## Scenario 7: doc sync

**S7-rg** (ripgrep)
> We are renaming the `--max-columns-preview` flag to `--max-columns-truncate` (and its negation
> to match). Do not change code. List every place outside the flag's own definition and the
> tests that tells a user about the old name and must be updated, and any place that mentions
> it but should be left alone.

ANSWER: `{"update": ["path:line"], "leave": ["path:line"]}`

**S7-vite** (vite), branch `topic`
> Branch `topic` has one commit on top of HEAD. Which docs did it make stale? Give each stale
> place as a line.

ANSWER: `{"stale": ["path:line"]}`

## Scenario 8: malware review (stub)

Waits on card 1498 (`rco-suspects-filter`) and its planted-code corpus. No task, key or run
until that corpus is committed; the tasks then join this file as a new kit version.

## Scenario 9: search by meaning (stub)

Waits on card 1484 (concept cold test), which shares its tasks. No task, key or run until card
1484 commits its task set; the tasks then join this file as a new kit version.
