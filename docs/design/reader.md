# Reader layer: one way to read file content (RCO 0.3.0)

Status: design lock for 0.3.0, card 1594 (rco-030-reader-rewrite), which builds on the 0.2.5 per-file
read cards 1590-1592. Names are settled. The reader layer shipped in 0.3.0: all six steps of
section 7 merged into release/0.3.0 (PRs #358 and #373-#378), and no "blob" exemptions remain
in the guard.

## 1. Outcome

Every byte of file content rco uses comes from one place, and every derived fact about a file
is kept by content id. After a one-file change, every command reads the changed blob and its
base side, and nothing else. A blob that the cache holds by id is never read.

- Content is read only inside an `AbstractSource` implementation (git today).
- Callers get data only from `BaseReader` subclasses (views), never raw bytes.
- A view is read through a cache: the cache answers; only misses read content, in one
  batch; the miss is built, stored, and returned from the cache row, so a hit and a miss
  return the same thing.
- Raw bytes live in memory for one run and are never stored.
- A guard test lists every call that reads file content and fails when one sits outside a
  source and is not on a shrinking exemption list.

## 2. Layers and names

```
commands (tests, map, forest, merge-check, diff, baseline, suspects, ...)
   |  ask for views by (path, content id)
BaseReader subclasses   TestUsesReader, TreeReader, ParseReader, NameReader, LangReader, ...
   |  name, version, parts(), build(path, bytes) -> JSON value
BaseReader              read-through logic: cache.get -> source.read(misses) -> build -> cache.put -> cache.get
   |                    \
AbstractSource           AbstractCache
 GitSource (now)          SqliteCache (now; the facts store)
 zip, svn, VSS (later)    memory-mapped file, MCP server, RDBMS (later)
```

- `AbstractSource` (`rco.core.reader`): `kind: str`; `read(ids) -> {id: bytes}`. One job. A
  content id is unique only inside its source (a git blob id is not a zip entry id).
  `GitSource(repo)` is `gitread.read_blobs` (its per-run memo stays inside it).
- `AbstractCache` (`rco.core.reader`): `get(view, keys) -> {key: bytes}` and `put(view, {key:
  bytes})`, first write wins. No SQL above this class. `SqliteCache` wraps
  `rco.store.facts`.
- `BaseReader(source, cache)`: class attributes `name`, `version`, `code` (modules whose
  edit drops the rows); `parts(sources, path, **ctx)` (what the key depends on besides the
  content id); `build(path, bytes, **ctx)` returns a JSON value (the codec is canonical
  JSON); `get(sources, paths, **ctx) -> {path: value}`. A subclass defines only those.
  `reader.like(Subclass)` binds a view to the same source and cache.
- `Sources` (`rco.core.sources`): path -> content id for one revision, plus lazy bytes
  through the reader. It is what the version-control adapter hands to readers.
- The version-control adapter (a later card: root, revisions, diff, history, simulated
  merge) is separate. It decides which (path, content id) pairs exist at a revision;
  readers decide how those ids are read and cached. They meet at `Sources(reader, entries)`.
  `gitread.ls_tree`, `resolve`, `merge_base`, `snapshot`, `diff` and the `git log|grep|
  merge-tree` calls belong to the adapter, not to the reader layer.

## 3. The cache key

`layer_key(view, SCHEMA, [source.kind, *parts], code_hash(*code), extractor versions)`:

| part | meaning |
|---|---|
| source kind | `git`, later `zip`, `svn`, ... (ids of different sources never collide) |
| content id | the blob id (inside `parts`) |
| view name | the cache row's kind (`file_facts`, `tree_scans`, ...) |
| view version | `BaseReader.version`; a bump drops every old row of the view |
| other parts | what the value depends on besides the bytes (roots of a repo, the path set, flags) |
| code hash | hash of the modules in `code`, so an edit to a rule needs no manual bump |
| extractor versions, SCHEMA | the language extractors in use; the blob-key schema |

Rows store canonical JSON of derived facts. Stale rows are never read: they have another key.
Open point for the owner: roots-dependent views (parse, test uses) key on the repo's sorted
top-level names, so adding a top-level package rebuilds them (cold cost once); a finer key
(roots the file imports) is possible later.

## 4. Every read_blobs and direct-git caller (release/0.2.5 head 660a453 plus the first slice), and where it goes

Direct blob readers (`gitread.read_blobs`, `git cat-file`):

| file:line | what it reads | moves to |
|---|---|---|
| core/gitread.py:93,102,116 | `_read_blobs`, `cat-file --batch` | `GitSource.read` (stays here; the only place) |
| core/reader.py:167 | `GitSource.read` | the source itself |
| core/build.py:108 | files a pack renders | `OutlineReader` (nodes of a file) |
| core/build.py:170 | one file's nodes (`nodes_of_blob`) | `OutlineReader` |
| core/pack.py:316 | base files for changed public names | `ContractReader` (public contract per blob) |
| core/modules.py:192 (cache at :200) | files of a module layout | `LayoutReader` |
| core/record.py:87 (cache at :90) | token estimate of one blob | `TokenReader` |
| measure/baseline.py:163 | files whose tokens it counts | `TokenReader` |
| measure/metrics.py:135,147 | code files and the map's files | `TokenReader`, `ContractReader` |
| measure/tasks/inputs.py:70 | one file's text for a task | `OutlineReader` (task text is derived; decide in step 5) |
| ci/suspects.py:664 | files it screens | `SuspectReader` (rule hits per blob) |
| ci/suspect_diff.py:93 | both sides of each changed file | `SuspectReader` |
| ci/affected.py:586 (cache at :590) | CI configs, `ci_text` | `CiTextReader` |
| prose/__init__.py:28 | files prose derives from | `ProseReader` |

Direct git that returns content, not through read_blobs:

| file:line | call | moves to |
|---|---|---|
| ci/fingerprint.py:82 | `git archive` of a tree to run a command | a `materialize(ids, dir)` method of the source (later); exempt until then |
| measure/tasks/commit_tasks.py:43,84 | `git grep` over a revision | the adapter's search, or a `SearchReader` over the source; exempt until then |
| core/gitread.py:233, measure/tasks/commit_tasks.py:130 | `git diff -U0` hunks | the version-control adapter (diff) |

Direct git with no file content (stay with the adapter, exempt in the guard): ci/passed.py:142
(`cat-file -e` tree exists), core/update.py:55 and core/gitread.py:219 (`diff --name-only`),
measure/tasks/subjects.py:45,53, measure/tasks/merge_tasks.py:9 (`log`, `merge-base`, `merge-tree`).

Views that already read through `Sources`, now onto readers:

| file:line | cache row | reader |
|---|---|---|
| ci/nodes.py:603,612 | `py_parse_blob` | `ParseReader` |
| ci/nodes.py:1256 | `file_facts` | `TestUsesReader` (built) |
| ci/nodes.py:1784 (shared with ci/affected.py scanners) | `tree_scans` | `TreeReader` (built) |
| ci/affected.py:295 | `name_tokens` | `NameReader` |
| ci/affected.py:228,308 | `readers_by_path`, `readers_in_dir` | `NameReader` (composite: key over the files it read) |
| ci/affected.py:562 | `select_nodes` | composite over blob ids; `BaseReader.cached` until a reader fits |
| core/edges.py:143,179; core/forest.py:134 | `repo_facts`, `file_edges_blob`, `entry_points` | `LangReader` (the #356 indexes) |
| core/pack.py:295 | `call_sites` | `ContractReader` |
| core/doclinks.py:287,290,846,889 | `doc_mentions`, `flag_mentions`, `doc_sections` | `DocReader` |
| prose/derive/call_index.py:264,297 | `word_runs`, `file_calls` | `ProseReader` |

Work-tree and host reads are not content of a revision and stay outside the reader layer
(named in the guard's exemption list): the language env probes (ci/env.py:245,319;
lang/docker/env.py; lang/js/envprobe.py; lang/jvm_testenv.py; lang/proto/env.py;
lang/ruby/envprobe.py; lang/rust/env.py; lang/swift/testenv.py; lang/terraform/env.py;
ci/fingerprint_run.py:42), rco's own config and store (core/config.py:170, store/sqlite.py:247,
init.py hook and agent file reads, core/sources.py code hash, ci/suspects.py:639,
core/textio.py:54), and files named on the command line (measure/metrics.py:228,415,
notice_heads.py:100, ci/check.py:236, ci/overlap.py:184, ci/live.py:201).
A later `WorktreeSource` could cover the probes; not in 0.3.0.

`TextReader` is not planned: raw text must not be stored, so a caller that wants text asks
for a derived view (outline, tokens, suspects), never the text.

## 5. The guard

`tests/test_reader_guard.py` (built): an AST walk of `src/rco` that lists every call that reads
file content: `read_blobs`, `read_bytes`, `read_text`, `read_outside`, read-mode `open`, and
`_git` / `subprocess` calls with a `cat-file`, `show`, `archive`, `grep`, `diff` or `blame`
argument. It fails when one sits outside a source module (`core/gitread.py`,
`core/reader.py`) and is not named in `EXEMPT` (file -> count, kind, reason; kinds: own,
named, worktree, git, blob). It also fails when an exempted file reads fewer times than
named, so the list can only shrink. The `blob` kind is every direct blob reader in section 4;
the last step empties it.

rco's own call index (`rco.core.contract.call_sites`) names the files that use an identifier
(first use per file, no receiver, no arguments), so it cannot tell a read of a config path
from one of a repo path or see the `"cat-file"` argument. Gap, candidate card: a `rco calls`
query (every site of a call by name, receiver and literal argument, with path:line, and a
`--not-in` path filter) would make the guard one rco check. Until then the guard is a plain
AST test, run on every PR with the suite. Step 1 checks that rco's own selection picks it for
a change to any module under `src/rco` (it walks that directory, which tree scans see) and
that CI runs it unselected on the release fold.

## 6. Acceptance (every step)

- A one-file change reads only the changed blob and its base side, for every command in the
  harness (`map`, `map --for`, `map --preload`, `tree`, `forest`, `diff`, `diff
  --stale-docs`, `tests`, `tests --list`, `merge-check`, `merge-check --order`, `suspects`,
  `map --doc-refs`, `baseline`): 1 or 2 reads. Counted by the source's own counter
  (`gitread.BLOB_READS`, moved into `GitSource`) and cross-checked with the git shim.
- Selections and outputs are byte-identical to 0.2.5 (release/0.2.5 head) on the harness
  diff and at least 2 other diffs, in `tests`, `tests --list` and `--cautious`, on a cold
  store, a warm store and a store filled by the previous commit.
- Cold-time numbers (the harness's cold run, fresh store) reported per command, before and after, with the added cold cost named.
- The guard is green with the exemption list as written in the PR.
- rco-selected tests plus the new tests pass at `-n 2`; the known xcode probe failure
  (`test_off_macos_the_xcode_probe_keeps_the_digest[c]`) is the only red.
- Each new test fails on the base and passes with the change.

Measured so far on the first slice (on 0.2.5 code, RCO at 8e7d78c, harness one-file change):
`tests` and `tests --list` read 70 blobs in 2.8 s before and 2 in 0.8 s after; cold 625 reads,
9.4 s before and 9.2 s after (no added cold cost seen); every other harness command reads 1
blob after the change (`baseline` 2), cold reads unchanged; 18 of 18 selection comparisons (6 diffs x `--list`, `--list --cautious`, report: the
harness diff, 2 other merge pairs from RCO's history and 3 synthetic one-file changes)
byte-identical on cold, warm and prepared stores; 720 pick scenarios identical to `pick_tests`.

## 7. PR split (each onto release/0.3.0, each verifiable alone)

1. **Reader core and guard, no behavior change.** `rco/core/reader.py` (`AbstractSource`,
   `GitSource`, `AbstractCache`, `SqliteCache`, `BaseReader`); `Sources` takes a reader; cache key
   gains the source kind (SCHEMA bump); `BLOB_READS` counter in `GitSource`; guard test with
   every current direct reader in `EXEMPT`; unit tests (pluggable source and cache, a view
   subclass, key per source kind). Verify: guard green; all harness outputs identical; reads
   unchanged.
2. **The `tests` path.** `TestUsesReader`, `TreeReader`, `ParseReader`, `NameReader`,
   `CiTextReader`; `pick_from_facts` replaces `pick_tests`; `select_nodes` uses the stored
   scans and facts. Verify: `tests` and `tests --list` read 2 after a one-file change;
   selections identical on harness + 2 diffs; cold numbers.
3. **The #356 indexes and docs.** `LangReader` (repo_facts, file edges, entry points),
   `LayoutReader`, `TokenReader`, `DocReader`, `ContractReader` (call sites). Verify: `map`,
   `map --for`, `forest`, `map --doc-refs`, `merge-check` stay at 1 or 2 reads; outputs identical.
4. **Pack and outline.** `OutlineReader` for `core/build.py`, `ContractReader` for
   `core/pack.py:316`; `diff`, `diff --stale-docs`, `map --preload`, `tree`.
5. **Measure, suspects, prose.** `TokenReader` / `ContractReader` in `measure/*`,
   `SuspectReader` in `ci/suspects.py` and `ci/suspect_diff.py`, `ProseReader`; decide the
   `measure/tasks/inputs.py:70` view. `baseline`, `suspects` at 1 or 2 reads.
6. **Delete the legacy.** Remove `cached_by_blobs`, `stored_by_blobs`, `per_blob`,
   `cached_by_reads` and `blob_facts` module functions once no caller is left; empty the
   `blob` kind of `EXEMPT` (the guard now allows only own, named, worktree and git
   non-content reads); decide `git archive` and `git grep` (source `materialize` / search).
   Verify: the whole acceptance list on every command.

Steps 2 to 5 may merge in any order after 1; step 6 is last. If a step is too big for one PR,
split it by command, keeping its acceptance.

## 8. Open points for the owner

- Roots in the key (section 3): rebuild on any new top-level package, or a finer key.
- `git archive` (ci/fingerprint.py) and `git grep` (measure/tasks/): source methods or
  the adapter.
- Work-tree probes: a `WorktreeSource` later, or they stay exempt for good.
- Whether `select_nodes` and the other composite rows (keyed by sets of blob ids) get a
  reader each, or stay `BaseReader.cached` calls.
