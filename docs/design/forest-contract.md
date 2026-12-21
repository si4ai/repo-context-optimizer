# Phase 2 Forest contract

Card 1180 (`repo-context-optimizer/phase2-step0-contract`), under card 1179
(`repo-context-optimizer/phase2-forest-release`). This is the shared
contract the Phase 2 steps build against, the same way
[tree-contract.md](tree-contract.md) served Phase 1. Step 0 lands it with the
frozen types and the stubs. Steps 1 to 6 then run in parallel, and each one
edits only the files it owns (see [Ownership](#ownership)). Step 7 is serial
and last: integration, replay and the 0.1.0 release.

Scope comes from the README: Concepts / Forest, Fingerprints, Incremental
update (rules 1 to 4), planned commands (`rco map`, `rco map --preload`), Storage
backends (SQLite only), and Roadmap Phase 2. The release is rough on purpose:
Python import edges only, package-grain modules (tree-contract section 4),
no override file, no mill backend, no triage, no A/B claim.

Zero network and no runtime dependencies, as in Phase 1. The LLM prose path
is a hook that ships off.

## 1. Module layout

```
docs/design/forest-contract.md  step 0. this file
src/rco/core/forest_model.py    step 0. FROZEN types and canonical JSON (sections 2-4)
src/rco/store/__init__.py       step 0. FROZEN Store protocol + MemoryStore fake (section 5)
src/rco/store/sqlite.py         step 0 stub (schema draft) -> step 1
src/rco/core/imports.py         step 0 stub -> step 2
src/rco/core/forest.py          step 0 stub -> step 2
src/rco/core/update.py          step 0 stub -> step 3
src/rco/prose/__init__.py       step 0 stub (queue worker) -> step 4
src/rco/prose/mine.py           step 0 stub -> step 4
src/rco/prose/check.py          step 0 stub -> step 4
src/rco/prose/llm.py            step 0 stub (hook, off) -> step 4
src/rco/core/pack.py            step 0 stub -> step 5
src/rco/cli.py                  step 0 adds update, pack, forest (exit 2 until built)
tests/test_phase2_contract.py   step 0
```

`ci/test-select.toml` needs no new rule: `src/**/*.py`, `tests/**/*.py`,
`tests/fixtures/**` and `tests/golden/**` already route to pytest.

## 2. Forest (`rco.forest/1`)

One entry per module of the Map at the same SHA:

| Field | Type | Source |
|---|---|---|
| `id` | str | module id (tree-contract section 4) |
| `layer` | int >= 0 | depth in the import graph after collapsing cycles; a module with no in-repo imports is 0 |
| `depends_on` | sorted ids | in-repo modules this module imports |
| `used_by` | sorted ids | exact mirror of `depends_on` |
| `entry_points` | sorted names | `[project.scripts]` names, `__main__` when the module has `__main__.py`, top-level COMMAND names |
| `owns.commands` / `owns.tables` / `owns.routes` | sorted names | COMMAND qualnames, TABLE and VIEW names, ROUTE names from the module's Tree |
| `tree_hash` | str | the module's TreeHash (tree-contract section 3) |
| `prose` | optional | `{text, source: mined, derived or llm, tree_hash, prompt_version, model_id}` |

Entries sort by `id`; `notes` (cycles, unresolved relative imports) sort as
strings. No line numbers and no stored stale flag anywhere. Canonical JSON is
`canon.canonical_json`; unknown keys are refused on read, as for Trees.

A cycle `a -> b -> a` collapses into one component; every member takes the
component's layer and the Forest gets one note `cycle: a b`.

## 3. ForestHash and staleness

```
ForestHash = sha256 of canonical
  {"schema": "rco.foresthash/1", "tree_hash", "edges" (sorted, unique depends_on),
   "prompt_version", "model_id"}
```

Mined prose uses `prompt_version = "mined/1"` and `model_id = ""`. Derived prose (`rco/prose/derive.py`, used when nothing can be mined) uses `prompt_version = "derived/1"` and `model_id = ""`. A prompt or
model change moves ForestHash and so invalidates only the prose (README
Fingerprints).

Staleness is computed at read time and never stored (rule 3):
`stale = prose is not None and prose.tree_hash != current tree_hash`
(`forest_model.is_stale`). Import edges are not in the Tree, so an
import-only change keeps TreeHash; edges are recomputed whenever ModuleHash
changes, and prose is copied forward on equal TreeHash only.

## 4. Pack (`rco.pack/1`) and update (`rco.update/1`)

`rco map [SHA] [--for FILE...] [--budget N]`. Budget is tokens: tiktoken `o200k_base` when installed, otherwise
characters / 3.5 rounded up (`forest_model.estimate_tokens`), default 12000,
measured on the rendered markdown.

JSON keys: `schema, sha, budget, used, forest[], trees[], hop[{id,line}],
trimmed[], stale[], notes[], built, calls[{path,line,name,text}]`. `calls`
(card 1360) is the first use, in each file that imports a --for file, of a
public name of that file whose contract changed since a base (HEAD for a
working-tree pack, the parent in `rco baseline`); empty otherwise. `trimmed` names every module or node that was
cut for budget, in the order cut. `stale` lists module ids shown with stale
prose.

Markdown follows the README example, plus a trimmed line:

```markdown
# rco map  (SHA=abc1234, budget=12000 estimated tokens)

## Forest
- <id>: <one line> (depends on: a, b) (used by: c)

## Trees (files imported by --for <files>; the --for files are not outlined)
### <id>
<one line per node of each imported file, the rco tree markdown>

## Call sites (changed public names of the --for files, first use in each file that imports them)
- <importer path>:<line>: <that line>

## One hop (name and one line)
- <id>: <one line>

# budget used: ~N / B estimated tokens
# trimmed: x, y
```

Without `--for` the pack is the Forest only and keeps the given budget. With
`--for`, the budget is min(`--budget`, half the estimated tokens of the
imported files), and when the `--for` files import no other file in the
repo, or that budget is under 128, the pack is a single `nothing to add`
line, exit 0 (card 1341). With `--for` the Trees section
holds the signatures of the files the `--for` files import, one hop in the
file import graph and across module boundaries, never the `--for` files' own
outlines (card 1340). Imported files are ranked nearest first: imported by
more `--for` files, then a smaller directory distance to the nearest
importing `--for` file, then path. With `--for` the Forest holds only
the owning modules and their one-hop modules (depends on and used by), and
the cut order is: those neighbor Forest lines, then Tree
nodes of the farthest imported file first, then the owners' Forest lines
(card 1342). A one-hop module is named once: as a Forest line, or as a hop
line if that Forest line was cut and the hop line still fits (card 1347).
Without `--for`, cut order when over budget: one
hop lines first, then empty Forest lines (layer 0, no edges, nothing owned,
no prose) from the deepest level up, then the remaining Forest entries.
A parent Forest line is kept
until all of its children are cut. Nothing is cut silently. After every content cut, a pack that is still over budget shortens the trimmed footer to counts; if only the header and footer remain, a note names that residue. That residue is a warning (a note, and a line on stderr), not a failed command: exit 1 when the pack shows a stale entry, else 0 (README Output contract).

`rco map --preload [NEW] [--name main]` prints an `rco.update/1` report:
`name, old, new, swapped, extracted[], queued[], notes[]`. A refused swap is
exit 0 with a note.

## 5. Store protocol (`rco/store/__init__.py`)

The README's five calls, plus the reads and writes they imply:

| Call | Rule |
|---|---|
| `put_node(kind, key, obj)` | content-addressed, idempotent; same key with other bytes raises `StoreConflict` |
| `get_node(kind, key)` | `None` on a miss |
| `list_by_sha(sha)` | the SHA's `IndexRow(module, module_hash, tree_hash)` rows sorted, `()` when not indexed |
| `set_pointer(name, old, new) -> bool` | the only pointer write; one atomic compare-and-swap; `old=None` means absent |
| `post_notice(text)` | optional; a store that cannot post prints to stdout |
| `get_pointer(name)` | read |
| `index_sha(sha, rows)` | whole index at once; same rows again is a no-op, other rows raise |
| `put_prose(module, prose)` / `get_prose(module, tree_hash=None)` | keyed by `(module, tree_hash)`; `None` reads the newest |
| `enqueue` / `queued` / `dequeue` | one row per `(module, tree_hash)`, which is the debounce |

Node kinds: `tree` (canonical Tree JSON keyed by ModuleHash) and `edges`
(`{"depends_on": [...]}` keyed by ModuleHash). `MemoryStore` is the fake every
step can use before step 1 lands; step 1's conformance suite runs against
both.

### SQLite schema (draft, needs the human's sign-off)

```sql
CREATE TABLE node      (kind TEXT, key TEXT, json BLOB, PRIMARY KEY (kind, key));
CREATE TABLE sha_index (sha TEXT, module TEXT, module_hash TEXT, tree_hash TEXT,
                        PRIMARY KEY (sha, module));
CREATE TABLE pointer   (name TEXT PRIMARY KEY, sha TEXT);
CREATE TABLE prose     (module TEXT, tree_hash TEXT, seq INTEGER, json BLOB,
                        PRIMARY KEY (module, tree_hash));
CREATE TABLE queue     (module TEXT, tree_hash TEXT, PRIMARY KEY (module, tree_hash));
CREATE TABLE notice    (seq INTEGER PRIMARY KEY, text TEXT);
```

No stale column (rule 3). `set_pointer` is
`UPDATE pointer SET sha=? WHERE name=? AND sha=?`, or `INSERT` when `old` is
`None` and no row exists, in one transaction; it returns whether a row
changed. The database is `.rco/rco.db` in WAL mode; first use adds `.rco/`
to `.git/info/exclude`, never to `.gitignore`. The plan draft named five
tables; `notice` is the sixth, so `post_notice` has somewhere to write.

## Ownership

| Step | Owns |
|---|---|
| 0 | this doc, `forest_model.py`, `store/__init__.py`, every stub above, the update/pack/forest branches of `cli.py` |
| 1 | `src/rco/store/sqlite.py`, `tests/test_store_sqlite.py`, `tests/store_conformance.py` |
| 2 | `src/rco/core/imports.py`, `src/rco/core/forest.py`, the `forest` branch of `cli.py`, `tests/core/test_imports.py`, `tests/core/test_forest.py`, `tests/fixtures/forest_*`, `tests/golden/forest_*` |
| 3 | `src/rco/core/update.py`, the `update` branch of `cli.py`, `tests/core/test_update.py`, `tests/core/test_update_props.py` |
| 4 | `src/rco/prose/`, `tests/test_prose_*` |
| 5 | `src/rco/core/pack.py`, the `pack` branch of `cli.py`, `tests/core/test_pack.py`, `tests/golden/pack_*` |
| 6 | `.github/workflows/release.yml` and the CI `package` job, `tests/test_wheel_smoke.py` |
| 7 | version, `CHANGELOG.md`, README status lines, `tests/test_replay.py`, `docs/baseline/phase2-dogfood.md` |

Changing a frozen type in `forest_model.py` or `store/__init__.py` is a
step-0 follow-up PR, sent to every open step first.

## Open questions (from the plan, for the human)

1. Mined prose on by default in 0.1.0, with only the LLM path off?
2. Who runs `tw rco map --preload` after merges (Validator after each merge is proposed)?
3. Store per worktree (`.rco/`, the README) or one shared store per repo through `RCO_STORE`?
4. `hypothesis` as a test-only CI dependency, or the seeded stdlib stand-in (proposed)?
5. TestPyPI rehearsal first, or one shot to PyPI?
6. Release gate: Validator Pass plus the human's GO on the SHA, or build-room consensus?
7. Sign-off on the SQLite schema above.

## Amendments in the steps 1 to 6 fold

- Applied: `rco map --preload` re-reads the pointer at swap time and compares against
  that value, not against the value read at start. This is the `fixed`
  variant of the SPIN model (`n >= pointer` inside the atomic step). A lost
  race retries when NEW still descends from the new pointer (step 3).
- Applied: the prose queue worker drops a queued row whose TreeHash the
  published pointer does not show. `rco map --preload` queues only after its swap,
  so such a row was superseded (step 4).
- Applied: `rco map` refuses `--budget` under 128 (exit 2). An owner Tree
  whose nodes are all cut loses its heading; its nodes are named in
  `trimmed` (step 5).
- Applied: the update/pack/forest placeholders are gone; all three are built.
- Applied (the `rco check` command was removed in 0.1.9, card 1398): `rco check` accepted an `rco.forest/1` file and reports `edge`
  findings from `forest.compare_edges` against the Forest computed from the
  code, the same graph `rco forest` shows (the #20 call).
- Applied: empty Forest lines are cut before Tree nodes, from the deepest
  level up; a parent line is kept until all of its children are cut (the
  #22 call).
- Open: name-in-Tree flags (`prose.flags`) are not shown in the pack or
  counted in `rco check` yet (step 7).

## Amendments in 0.1.2

- Applied: `depends_on` covers JS/TS, Go, Rust, Java, shell and PowerShell as
  well as Python (`rco/core/edges.py`, with one rule per language in
  `rco/lang/<language>/edges.py` since card 1372). Only specifiers that
  resolve to a tracked file count; registry packages, the standard library and
  computed paths add no edge. Comments and strings are masked first, so a
  commented-out import adds no edge. Java (0.2.0, card 1362): `import
  a.b.C;` maps to the file whose path ends in `a/b/C.java` under any source
  root; the importer's own `package` line picks the root when two match
  (an `android/` twin, say), a package import maps to the classes of it the
  file names, and a same-package class the file names counts with no
  import, in any source root that holds the package (a `src/test/java`
  file names a `src/main/java` class). A class counts as being in the
  package when its own `package` line says so, so `a/b/util` does not
  stand in for `package util;`; files with no `package` line share the
  default package in every root. Twin files that tie on every rule all
  get an edge.
  C# (0.2.0, card 1363): `using N;` (also `using static`, an alias, and
  `global using`) and the file's own namespace with its parents map to the
  files that declare a type the file names in that namespace, so a file in
  the namespace needs no `using`; a partial type links all its files in the
  nearest project. A `.csproj` `ProjectReference` (followed transitively)
  limits which projects a file can see; a file under no project sees all
  projects. Twin types in projects equally near the file all get an edge.
  Kotlin (0.2.0, card 1364): the `package` line of every file is indexed,
  not the folder, with the top-level names it declares (classes, objects,
  typealiases, functions, properties). `import a.b.C` (also `as`, nested
  names such as `a.b.C.Inner`, and `a.b.*`) maps to the files declaring that
  name in package `a.b`; a Java class is found the same way, and a Java file
  sees Kotlin declarations by its imports and its own package. A file sees
  the other files of its own package in any source root. Twin declarations
  (a `commonMain` and a `jvmMain` file, say) that tie on every rule all get
  an edge. A file with top-level functions or properties is also known by
  its JVM facade class (`FooKt`, or the name of `@file:JvmName`), so a Java
  file that imports or names it reaches the file.
  PHP (0.2.0, card 1365): `use A\B\C;` (also a group `use A\{B, C as D}`,
  `use function` and aliases) and a name the file writes in its own
  namespace or fully qualified (`\A\B`) map through the composer.json
  `autoload` and `autoload-dev` psr-4 tables (the longest matching prefix;
  every composer.json of the repo counts, relative to its own folder, so a
  split package such as `src/Illuminate/Bus/composer.json` works) to a file.
  A name no prefix finds is looked up by the namespace and name the files
  declare, which also covers classmap directories. A literal `require` or
  `include` path maps directly; a dynamic path adds no edge. A call to a
  global function adds no edge unless the file imports it, so a helpers
  file is not linked everywhere. Twin declarations that tie all get an
  edge.
  Ruby (0.2.0, card 1366): `require_relative` with a literal path resolves
  from the file's own directory. `require`, `autoload` and `load` with a
  literal path resolve against the load paths: `lib/` (and rspec's `spec/`
  and minitest's `test/`) beside the repo root and each Gemfile, gemspec or
  Rakefile, plus the gemspec `require_paths`, `$LOAD_PATH` entries and
  `-I` or `t.libs` entries those files name; of several load paths that
  hold the file, the nearest to the requirer wins.
  `File.expand_path('x', __dir__)` and `File.join(__dir__, 'x')` count as
  literal; an interpolated or computed path (`Dir[...]`, `"x/#{y}"`) adds
  no edge. A constant the file names (`Base`, `Foo::Bar`) resolves as Ruby
  looks it up, innermost enclosing class or module first, then the top
  level, to the files that define that class, module or constant; a module
  that only holds other types is not a definition, so a namespace such as
  `RuboCop::Cop` reopened in every file links nothing. Of several defining
  files, the one whose path spells the constant (`A::FooBar` in
  `a/foo_bar.rb`) wins, then the nearest.
  Swift (0.2.0, card 1367): modules come from SwiftPM. Every Package.swift
  is read as text, never run: each `.target`, `.testTarget`,
  `.executableTarget`, `.macro` and `.plugin` maps its `name:` to its
  `path:` (default `Sources/<Target>`, `Tests/<Target>` for a test target,
  relative to the Package.swift folder); a `.target(name:)` inside a
  target's dependencies is a dependency, not a target. A file belongs to the
  target whose folder holds it (the longest one). A file under no target
  (an Xcode project with no Package.swift) belongs to its top-level folder,
  best effort, and that folder name is what `import` finds. Files of one
  module need no import, so a file gets an edge to each file of its own
  module that declares a top-level name the file uses (not `private` or
  `fileprivate`). `import M` adds the files of module M that declare a
  public (`open`, `public`, `package`) top-level name the file uses;
  `@testable import M` also counts internal names. A module named by an
  import that is not in the repo (Foundation, XCTest) adds nothing.
  CSS (0.2.0, card 1369): `@import` with a literal path (`"x.css"`,
  `'x.css'` or `url(x.css)`) and `url()` of another `.css` file, relative to
  the file's folder (a query or `#` part is dropped). A URL with a scheme
  (`http:`, `data:`, `chrome:`), a `//` or `/` path, a template, or a path
  not in the repo adds no edge. Class and id use from HTML, JS and TS files
  is not linked.
  Rust (0.2.0, card 1424): each crate's module tree is built the way rustc
  builds it, from every crate root Cargo knows: `src/lib.rs` (or `[lib]
  path`), `src/main.rs`, `src/bin/*`, `build.rs`, the `path` of every
  `[[bin]]`, `[[test]]`, `[[example]]` and `[[bench]]`, and `tests/*`,
  `examples/*` and `benches/*` that no other root declares with `mod`. A
  `mod x;` maps to `x.rs` or `x/mod.rs` (beside a crate root or `mod.rs`
  file, under `foo/` for `foo.rs`), inside an inline `mod a { }` block too,
  and `#[path = "..."]` names the file directly. A `use` path (brace groups
  and `as` too) starting at `crate::`, `self::`, `super::`, a child module
  or a workspace crate walks that tree to the deepest module it names; the
  name left over follows the module's `pub use` (also `pub(crate)`, a
  glob, and `pub extern crate x as y`) to the file that holds it. A file no
  crate root reaches keeps the directory rule. `std`, registry crates and
  paths written outside `use` add no edge.
  Terraform and OpenTofu (0.2.1, card 1429): a module is a directory, so a
  `.tf` file links the file of its own directory that declares what it
  references (`var.X`, `local.X`, `module.X`, `data.T.N`, `T.N`); a
  `module` block with a `./` or `../` source links every configuration file
  of that directory, and `${path.module}/FILE` links FILE. A test file
  (`*.tftest.hcl`) links every configuration file of the module it runs
  against (its directory, or the one above `tests/`), the
  `terraform.tfvars` and `*.auto.tfvars` there and beside it, and the
  module a `run` block's `module.source` loads. Registry, git and archive
  sources, and `.tf.json` files, add no edge.
- Applied: modules come from the layout in tree-contract section 4
  (amended): `rco.toml`, then manifests, then directories. `rco forest`,
  `rco map` and `rco map --preload` both use the layout read at the
  SHA they work on.
- Applied: the store comes from `rco.toml` (`backend`, `[store]`), read
  from the working tree (`rco/core/config.py`): `sqlite` at `[store] path`
  (default `.rco/rco.db`) or an `rco.backends` entry point
  `factory(repo, options) -> Store`. `mill` and `mcp` are usage errors
  until they ship. The conformance suite moved to `rco.store.conformance`
  so an installed adapter can run it.
