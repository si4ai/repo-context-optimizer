# How `rco tests` selects tests, and how it can miss

`rco tests BASE HEAD` lists the tests a change can reach. It has two modes.

| Mode | What runs | Use it when |
|---|---|---|
| default: the direct set | only the tests that directly reach the change: test functions that name a changed function, class or constant, or something that calls it, followed through imports, fixtures and plugin tables | something later runs the full suite (a merge queue full run, a fold, a nightly job) |
| `--cautious` (or `cautious = true` under `[tests]` in `rco.toml`) | the direct set, plus everything rco is unsure about (listed below) | the selected run is the only test run, or it writes a pass record that later runs trust |

`rco init --ci-tests` writes a workflow that passes `--cautious`, because that job is
the only test run and it records the tree green. This repo's own CI uses the direct set,
because the fold runs the full suite. Windows runs on a release fold into
main (a pull request from `release/*` whose base is `main`) and on a `v*` tag, not on
every merge into main: there the Windows suite runs, and a red run
fails `ci_gate`. The macOS job is dropped from the gate plan until it can run
reliably on hosted runners. Other pull requests into `main`, merge-queue runs, and card pull
requests and merge-queue runs into a release branch skip them. Linux keeps covering
functionality on every card PR and queue run.

Neither mode proves a change safe. Each can miss a failure for the reasons below. The
table says which ones `--cautious` covers and which only a full run covers.

## How the direct set is built

1. The import graph gives the files that import the changed file, directly or
   through other files.
2. Inside those files, rco follows names from the changed functions, classes and
   constants to everything that uses them, to a fixed point.
   - A method name that two or more classes define, or that a builtin type also has
     (`.get`, `.extract`), is followed through its class, not through every
     `x.extract()` call.
   - A name a module defines (`source`, `_strings`) is that module's own; a namesake
     another module defines is a different function. `from a.b import n` takes `a.b`'s
     `n`: a changed `n` of another module does not reach it. A relative import has no
     path rco can read, so there it falls back to the name.
   - `from a.b import x as y` binds `y` to `a.b`'s `x`, so a changed `x` of `a.b`
     reaches the importing module through `y`, even when that module also defines
     its own `x`.
   - A module function is reached as the bare name, as `mod.name` through an import
     alias, or as `x.name` when no class defines the attribute `name` (a method, a
     class field, a `self.name = ...`) and no builtin type has a method `name`.
     `s.index(x)` on a str, or `row.source` on a dataclass, is not a call of a module
     function `index` or `source`.
   - A string or keyword argument that only looks like a name (`{"tokens": 1}`,
     `Pack(tokens=1)`) is not a call of a function `tokens`. The name argument of
     `getattr`, `setattr`, `hasattr`, `patch` and `import_module` is.
   - A file that walks the directory a changed path lies in counts as changed.
     When the walk sits in a method, the method's bare name (such as `.handle`)
     would match every `x.handle` call. If several classes define that name, the
     direct set drops it, as it does for a changed method; `--cautious` keeps it.
   - A changed method of a private class (`_Parser.next`) reaches the code that names
     the class (the function that builds it), not every `x.next()`.
   - A plugin table (a tuple, list, dict or comprehension whose entries each name a
     different plugin, such as the language registry) does not make one plugin reach
     the others. A change to one entry reaches the table's users only in tests that
     name that entry's key: its strings (`"kotlin"`, `".kt"`) or the part of the
     module path only it imports (`rco.lang.kotlin`). The test's own path counts, so
     `tests/lang/kotlin/` names `kotlin`.
   - `from rco.lang.go.lex import LEXER` in a test is Go's `LEXER`: a changed
     `LEXER` of another module does not select that test.
3. A test function runs when it uses a reached name, or asks for a fixture that
   does. A test class is one whose name starts with `Test`, or whose base name
   contains `Test` or ends in `Case` (such as Django's `SimpleTestCase`). An autouse fixture, hook or `pytestmark` in a `conftest.py` above a test
   runs every test under it when its code reaches the change.

## Data and config files

A changed file that is not code has no import edges, so rco finds its readers by what the code says about it. In order:

1. **By name.** A code file whose text names the file (`"verify/a.json"`, `tools/words.txt`), in any language. In Python a comment or docstring is prose.
2. **By glob, in every language but Python.** A code file with a quoted glob literal the file matches: `glob.sync("verify/*.json")` (JS/TS), `filepath.Match("verify/*.json", name)` (Go), `glob::glob(...)` (Rust), `getPathMatcher("glob:verify/*.json")` (Java), `Directory.GetFiles(dir, "*.json")` (C#), `Dir.glob(...)` (Ruby), `glob('verify/*.json')` (PHP), and so on. A shell script also counts a bare glob (`for f in verify/*.json`). A literal is relative to a directory the text does not give, so `*.tsv` matches a `.tsv` at any depth and `verify/*.json` matches `x/verify/y.json`: it can pick too many tests, not too few. Brace groups (`data/{a,b}.json`) are spelled out; a bare `*` or `*.*` matches everything and is dropped. The literals of a file are kept by its blob id, so a warm run reads nothing.
3. **By a Python walk or glob with a file-kind pattern.** `Path(...).glob("verify/*.json")` and `glob.glob("verify/*.json")` are resolved with `ast` (the directory scan above). A scan whose pattern is a kind of file stands in for the file's readers. A walk of every file (`rglob("*")`) does not: it still adds its tests, but the file keeps the full-suite fallback unless something else reads it.
4. **By declaration.** `[[tests.readers]]` in `rco.toml`:

   ```toml
   [[tests.readers]]
   paths = ["tools/hygiene_words.txt"]   # globs, from the repo root
   tests = ["tests/test_hygiene.py"]      # test file globs that run whole; [] means no test reads them
   ```

   A rule whose test globs match no test at HEAD runs every test (a stale rule never selects nothing). A declaration never narrows test config or infra or `rco.toml` itself.
5. **Metadata only.** A change to `pyproject.toml` (the `[project]` keys version, description, authors, maintainers, urls, keywords, classifiers, readme, license), `Cargo.toml` (`[package]` metadata), `package.json` or `composer.json` (version, description, author, license, keywords, homepage and the like) is a data file when the document is otherwise equal: it picks its readers (by name, glob or declaration), and runs every test when it has none. A dependency, build, script or tool table, or a file that does not parse, stays test config. The check reads the two versions once and keeps the verdict by their blob ids. Other manifests (`go.mod`, `pom.xml`, `build.gradle`, `*.csproj`, `Gemfile`, `Package.swift`) have no metadata check yet and always run every test.

With none of these, the file's readers are unknown: every test runs and `reasons` says `not code and no code file names it, so its readers are unknown`. The way out is a declaration, or `--ignore` or `[tests] ignore` for a file no test reads. Per language: [data and config files by language](../languages.md#data-and-config-files-by-language).

## Output fingerprints for shared code

Shared code (a scanner, a parser, a renderer) reaches every consumer's tests, so
the direct set for a change to it is most of the suite, even for a refactor that
changes no output. A fingerprint lets the repo say what changed instead:

```toml
[[tests.fingerprint]]
paths = ["src/rco/lang/engine.py", "src/rco/lang/lexkit.py", "src/rco/lang/*/lex.py"]
command = ["rco", "fingerprint", "--call", "rco.lang.engine:_scan", "..."]   # prints {"kotlin": "<sha256>", ...}
own = ["tests/lang/test_engine.py", "tests/lang/test_lexkit.py"]
entry = ["scan", "_scan"]                       # optional: what the command runs
```

When every changed file is in `paths`, rco runs `command` in a copy of the BASE
tree and of the HEAD tree and compares the hashes:

- no key changed: only the `own` tests run;
- some keys changed: `own`, the selected tests that name a changed key (in their
  path or text, as a whole word), and the selected tests that name no key;
- the command fails or prints something else, a changed file is outside
  `paths`, or (with `entry`) a changed name is reached by code other than the
  entries: the usual selection.

### Scope, not language

An entry is about a scope, not a language: `paths` is any module, subtree or set of
globs of shared code, `command` is any program that prints a JSON object of keys to
hashes, and `own` is that scope's own tests. A key is whatever the repo partitions its
output by (a format, a plugin, a route, a locale); rco only compares the hashes and
matches a key against a test's path and text as a whole word. rco does not know which
keys are languages. Each entry is opt-in, and a repo without `[[tests.fingerprint]]`
gets the usual selection.

`rco fingerprint` is a command for the common shape, a Python function measured over
a fixed corpus; any other repo or language can give its own command instead. It runs
the function as `func(text, arg)` for every key and every corpus text and prints each
key's sha256:

```toml
command = ["rco", "fingerprint", "--call", "pkg.mod:render", "--key", "html", "--key", "text",
           "--dir", "tests", "--source-strings", "--generate", "2000", "--seed", "1",
           "--pieces-json", "[\"<\", \">\", \"&\", \"a\", \" \"]"]
```

A command that starts with `rco` runs the same rco that is selecting (not another on
`PATH`), in a copy of the BASE or HEAD tree, and measures the code in that tree.

What the hashes cover is the miss mode of this section: output for an input the corpus
does not hold, output the command does not read (time, order, side effects), and keys
the command does not list. A key one side lacks counts as changed. The corpus a repo
chooses (its test data, the string constants of its tests, seeded random text) should
hold what its tests feed the code.

A selected test that names no key is kept, because it may feed any mode. In this repo
a Kotlin change that does alter Kotlin output (a lexer rule) keeps 18 test files: the
Kotlin tests, the two `own` files, and 13 that name no key. Of those 13, five read
every file under `src/rco/lang/` as text (layout, architecture and docs checks), and
eight reach the scanner through calls: `test_registry` and `test_extract` loop over
every language, `test_spec` and the jvm env test build a repo, and `test_affected`
runs `rco tests`, which refreshes the map through the scanner. None names a
scanner mode, but each can run one; rco cannot tell from the names whether its
fixtures hold Kotlin. That is a reach of the code, not a selection rule to fix.
Naming the mode in the test (a fixture path under the language's directory) makes
the key match and drops it from the other languages' runs.

`--cautious` never narrows by fingerprint. This repo's command hashes
`rco.lang.engine.scan` in every scanner mode over every text file under tests/,
every string in the test files, and 8000 generated texts.

## Ways a selection can miss a failure

| # | what fails | example | `--cautious` | what catches it |
|---|---|---|---|---|
| 1 | overlapping PRs that merge together or near each other | PR A renames a helper, PR B adds a new caller of the old name. Each passes alone against its base; the merged tree fails. | no | the merge queue run on the combined tree (`rco tests` on the queue's base..head selects the union), or a full run after merge. `rco merge-check` shows the overlap before it happens |
| 2 | dynamic imports | a test does `importlib.import_module(f"rco.lang.{name}.extract")` (a literal name, `import_module("rco.lang.go.extract")`, is an import edge) | yes: a test file with `importlib` or `__import__` runs whole | full run, for a dynamic import in non-test code |
| 3 | plugin tables and registries | a test calls `lang_of("x.kt")` with the path built at runtime (`"x." + ext`), so it never names `kotlin` or `.kt`; or a table entry has no key of its own | partly: an entry with no key reaches every user of its table, and data files a test names count as naming their keys | full run, for a key built at runtime |
| 4 | plugins rco cannot see | entry points in `pyproject.toml`, `getattr(module, name)`, a plugin found by scanning a directory at runtime | partly: a file that walks a changed file's directory runs (both modes), dynamic imports in tests run whole | full run |
| 5 | autouse and shared fixtures, `conftest.py` | an autouse fixture passes `"facts"` to `monkeypatch.setattr(store, "facts", ...)`: the string names the function it replaces | yes: string arguments of an autouse fixture count as uses. A changed `conftest.py` with module-level code runs everything under it in both modes | `--cautious`, or a full run |
| 6 | test files no test function reaches | a test module calls `cli.setup()` at import time, or a class attribute reaches the change, and no test function names it | yes: every file the import graph picked runs, a file with no reached function runs whole | `--cautious`, or a full run |
| 7 | `parametrize(..., indirect=...)` | a parameter feeds a fixture by name in a way rco does not map | yes: the file runs whole | `--cautious`, or a full run |
| 8 | data, fixture and config files read at runtime | a test reads `tests/fixtures/select/kotlin/a.kt`; a change to that `.kt` file, or to `rco.toml`, `pyproject.toml`, `setup.cfg` | partly: files read by path (`open("...")`, `subprocess.run(["sh", "ci/x.sh"])`), by a glob literal in any language, by a Python scan with a file-kind pattern or by a `[[tests.readers]]` rule are mapped in both modes (see Data and config files); build and config files run every test in both modes, except a metadata-only manifest change | full run, for a path built at runtime |
| 16 | a file named only in prose | a change to `docs/BUILD.md`, read by code that builds the path from parts, while the only literal is an error message `"see BUILD.md, then run ..."` | yes: any string holding the file's name counts as naming it; the direct set takes only a string that is the path (`"docs/BUILD.md"`, `"BUILD.md"`) | `--cautious`, or a full run |
| 9 | environment and toolchain drift since the pass record | the same tree passed on Python 3.12; the runner moved to 3.13, or a dependency resolved to a new version | no (`--passed` keys records on an environment digest: runtime, OS, libc, container image, resolved dependencies, `[tests.env]`; drift outside that digest is not seen) | a full run on a schedule, or a new digest component in `[tests.env]` |
| 10 | generated code | `_pb2.py` stubs regenerated from a `.proto` change, or code written at import time | no | the generator's own test, a full run |
| 11 | order and global state | a selected test passes alone but failed in the full suite because an earlier test leaves a cache, an env var or a module global behind; or the reverse | no | full run (ideally in random order) |
| 12 | non-Python callers | a shell script, a Makefile, a GitHub workflow or JS code calls a Python entry point; a Python test runs a script by path | partly: a script a Python test runs by a path in a string is mapped (both modes); infra and workflow files run every test | full run |
| 13 | name collisions the other way | the direct set treats two modules' `_x` (or `source`) as different functions, and a test's own `_x` as its own; code that reaches a name through `module.x` from elsewhere is followed only when that module is in the import graph, and a `from . import x` relative import is followed by name | partly: private names stay per module, everything else is followed by name | full run |
| 14 | strings and keywords that name code | `getattr(obj, "run")`, `mock.patch("rco.core.facts.load")` in a test body; or a dict key `"run"` that is also a function name | partly: the name argument of `getattr`, `setattr`, `hasattr`, `patch` and `import_module` counts as a use in both modes; every other identifier-shaped string or keyword (`{"run": 1}`, `f(run=1)`) counts only with `--cautious`, in source and in tests alike, and in autouse fixtures | full run, for a name built at runtime |
| 15 | selection bugs in rco itself | a construct rco's parser misreads | no | full run; report it |
| 17 | attributes that share a module function's name | `cfg.source` read from a dataclass field `source` while another module defines `def source(...)`; a module passed around as an argument and used as `mod.source()` while some class also has a `source` | yes: `x.source` reaches the function again | `--cautious`, or a full run |
| 18 | methods of a private class | `_Parser.next` is edited and another module calls `p.next()` on a `_Parser` it received from a public function | yes: a method taints its name again | `--cautious`, or a full run |
| 19 | pass records of a narrowed run | CI ran the direct set, recorded the tree as passed, and a later run starts from that record, so a failure the direct set missed is never run for the earlier diff | n/a: a direct-set run records `-narrowed` (it still skips an identical tree, and is never the base of a later selection); a run of every test, or of `--cautious`, records a full pass | the full run in the release fold, which reads no record |
| 20 | a fingerprint that misses an input | a Kotlin rule changes how `"""a""""` closes, and no fixture, test string or generated text holds four closing quotes, so the hash does not move and only the own tests run | yes: `--cautious` never narrows by fingerprint | a wider fingerprint corpus, or a full run |
| 21 | a fingerprint key a test does not name | a test feeds `x.kt` to the extractor and never says `kotlin`, and lives outside `tests/lang/kotlin/` | yes, as above | full run |

When rco cannot tell at all, it runs every test in both modes and says why in
`reasons`: a changed build, lock, CI or config file (`pyproject.toml`, `setup.cfg`,
a top-level `conftest.py`, requirements files), a data or config file no reader of any kind
(name, glob, scan or declaration) reaches, or a
first push with no base. A metadata-only change to a manifest is not one of these (see Data and config files).

## Known couplings between languages

An edit to one language's extractor selects that language's tests and, through shared
code, a small set of others. These are real imports or registry uses, not name clashes,
and they stay: shared code changes rarely, and a change there should run what uses it.
`tests/ci/affected/test_affected_languages.py` lists the ones it allows.

- go and kotlin reach swift (swift's tests build Kotlin and Go sources).
- java reaches kotlin and the stub index; csharp, pyi and proto reach the stub index.
- ruby reaches python (the python CLI and route tests load Ruby files).
- js reaches docker, graphql, the single-file components and the stub index.
- sql and python are wired into the core of every command that maps a repo, so a change
  to either reaches every end-to-end test.

## Reading the report

`rco tests --format json` has `"cautious": true` or `false`, `tests` (the test files
that run), `nodes` (the test IDs), `whole` (each file that runs whole, with why) and
`why` (each test's reason: the changed names it uses, or the import path to the change).

## Tests that matter on one OS

`rco tests --os linux|windows|macos` keeps, for one OS, only the tests that matter there, so Windows and macOS jobs need not rerun OS-independent tests. See [OS test selection](os-test-selection.md).
