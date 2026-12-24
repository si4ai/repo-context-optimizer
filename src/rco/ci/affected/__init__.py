"""Test selection from a diff: which tests can see a change (`rco tests`; card 1400 renamed it from affected).

A test is selected when it is a changed file or reaches a changed file
through in-repo imports (Python, JS/TS, Go, Rust, shell; rco.core.imports and
rco.core.edges). The import graph is read at both BASE and HEAD, so a test that
imported a file the change deletes is still selected. Python imports also
resolve from the importing file's own directory, as pytest's default
rootdir-insertion mode sees them.

A changed file is also read "by path" by every code file whose text names
its file name (`ci/report.sh`, `data/cases.json`): a test that runs a
script or opens a data file selects itself, and a helper that does so
selects the tests that import it. This is a text match, so it can select
too much, never too little, for files named in full. In a Python file a
comment or docstring is prose, and a file that builds no path inside the
repo names in a dict key or after a parameter (`tmp_path / "README.md"`)
the files it writes, not ours.

A changed non-code file is also read by a code file that holds a glob literal it matches
("verify/*.json"; any language but Python: rco.ci.data_readers), by a Python walk or glob with a
file-kind pattern, and by a [[tests.readers]] rule of rco.toml (card 1626). A manifest change that
touches only metadata keys (version, description ...) is a data file, not test config.

A changed file is also read by every Python file that walks or globs the
repo directory it lies in (`SRC.rglob("*.py")`; rco.ci.nodes.tree_scans),
so a new module selects the test that checks every module. A scan only
adds tests: it never stands in for a file's other readers.

What neither can see makes the answer "run everything" (`run_all`), with
each reason listed:

- test config and infra (`pyproject.toml`, `pytest.ini`, `tox.ini`,
  `setup.cfg`, a top-level `conftest.py`, lock and requirements files,
  `package.json`, `go.mod`, `Cargo.toml`, `Makefile`, `rco.toml`, CI
  workflows, and each language's build files in `BUILD_FILES`: `*.csproj`,
  `*.sln`, `*.props`, `build.gradle(.kts)`, `pom.xml` and so on; see
  `is_infra`), even when a code file names one (an infra file under
  `fixtures/`, `testdata/`, `test_data/`, `golden/` or `__tests__/` is test
  data; one under `test/` or `tests/` is not);
- a changed file that is not code, not docs, and named by no code file;
- a changed file of a language with a `ci_infra` rule (rco.registry:
  Dockerfiles and Compose files; Terraform files when Terratest,
  kitchen-terraform or Python `tftest` drive them) when the repo's CI config
  (`.github/workflows/`, `.gitlab-ci.yml`, `.circleci/`, `.buildkite/`,
  `azure-pipelines.yml`, `bitbucket-pipelines.yml`, `.travis.yml`,
  `Jenkinsfile`), its top-level `Makefile` or `justfile`, or a test file
  matches it (`docker`, `podman`, `buildah`, `kaniko`, `testcontainers`):
  the tests may run in the image it builds. With no match, such a file
  selects the tests that reach it by import or name it by path, and none
  when nothing does (a deploy-only Dockerfile).
- a changed contract (rco.registry `contract`: `.proto`, `.graphql`)
  outside test data that no file of another language reaches through
  the import graph, stub edges included (rco.lang.stubs): its generated
  code is built where rco cannot see, so its readers are unknown.

Docs (`*.md`, `*.rst`, `*.adoc`, `LICENSE` and the like, anything under a
`docs/` or `doc/` directory) that no code file names select nothing; a PR
of only such docs needs no tests (`select` is "none"). Files under a test
directory (`tests/`, `fixtures/`, `testdata/`, ...) are never docs.
`--ignore GLOB` drops paths a repo knows no test reads. A changed nested
`conftest.py` selects every test under its directory. Imports computed at
run time, and files opened by a computed name or a glob of a directory
the AST does not resolve, are not seen.

Test files: Python `test_*.py` and `*_test.py` (pytest's default); Go
`*_test.go`; JS/TS `*.test.*`, `*.spec.*` or under `__tests__/`; Rust
`.rs` directly in a `tests/` directory; Java `*Test.java`, `*Tests.java`,
`*IT.java`, `*TestCase.java`, `Test*.java` or under `test/` or `tests/`; C#
`*Test.cs`, `*Tests.cs`, `*TestCase.cs`, `*Fixture.cs` or under `test/`,
`tests/` or a `*.Tests` directory; Kotlin `*Test.kt`, `*Tests.kt`, `*IT.kt`,
`*TestCase.kt`, `*Spec.kt` or under `test/`, `tests/` or a `*Test` source set;
Vue, Svelte and Astro components are never test files (their JS/TS
tests reach them by import). PHP `*Test.php`, `*Tests.php`,
`*TestCase.php` or under `tests/` or `test/`; Swift `*Test.swift`,
`*Tests.swift`, `*Spec.swift` or under `Tests/`, `tests/`, `Test/`, `test/`
or a `*Tests` target folder; Terraform and OpenTofu `*.tftest.hcl` and
`*.tofutest.hcl`.
"""
from __future__ import annotations

from rco.ci.affected.path_classes import (
    BUILD_FILES,
    NO_BUILD_FILES,
    _CI_DIRS,
    _CI_NAMES,
    _DOC_DIRS,
    _DOC_EXT,
    _DOC_NAMES,
    _FIXTURE_DIRS,
    _INFRA_DIRS,
    _INFRA_GLOBS,
    _INFRA_NAMES,
    _INFRA_PREFIX,
    _INFRA_SUFFIX,
    _TEST_DATA_DIRS,
    _TEST_DIRS,
    _ci_rx,
    _python,
    ci_infra,
    is_ci,
    is_code,
    is_doc,
    is_infra,
    is_test,
    unread_contract,
)
from rco.ci.affected.path_readers import (
    CodeNameReader,
    NameReader,
    _NAME_CHARS,
    _NAME_RUN,
    _in_dir_names,
    _name_tokens,
    _named,
    _readers_by_path,
    _readers_by_tokens,
    _run_names,
    _scanners,
    readers_by_path,
    scanners,
)
from rco.ci.affected.selection import (
    Affected,
    Selection,
    _package_mates,
    _reverse,
    _why,
    inert_manifests,
    select,
    selection,
)
from rco.ci.affected.run import (
    AffectedReport,
    CiTextReader,
    SCHEMA_TESTS,
    _by_fingerprint,
    _code_sources,
    _cover_tests,
    _select_nodes,
    affected,
    ci_text,
)

__all__ = [
    "Affected",
    "AffectedReport",
    "BUILD_FILES",
    "CiTextReader",
    "CodeNameReader",
    "NO_BUILD_FILES",
    "NameReader",
    "SCHEMA_TESTS",
    "Selection",
    "_CI_DIRS",
    "_CI_NAMES",
    "_DOC_DIRS",
    "_DOC_EXT",
    "_DOC_NAMES",
    "_FIXTURE_DIRS",
    "_INFRA_DIRS",
    "_INFRA_GLOBS",
    "_INFRA_NAMES",
    "_INFRA_PREFIX",
    "_INFRA_SUFFIX",
    "_NAME_CHARS",
    "_NAME_RUN",
    "_TEST_DATA_DIRS",
    "_TEST_DIRS",
    "_by_fingerprint",
    "_ci_rx",
    "_code_sources",
    "_cover_tests",
    "_in_dir_names",
    "_name_tokens",
    "_named",
    "_package_mates",
    "_python",
    "_readers_by_path",
    "_readers_by_tokens",
    "_reverse",
    "_run_names",
    "_scanners",
    "_select_nodes",
    "_why",
    "affected",
    "ci_infra",
    "ci_text",
    "inert_manifests",
    "is_ci",
    "is_code",
    "is_doc",
    "is_infra",
    "is_test",
    "readers_by_path",
    "scanners",
    "select",
    "selection",
    "unread_contract",
]
