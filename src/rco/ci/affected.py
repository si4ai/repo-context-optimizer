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

import hashlib
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Mapping, Sequence

from rco.ci.nodes import Nodes, code_text, reads_repo, scanned, select_nodes, tree_scans, tree_scans_in
from rco.core.reader import BaseReader, GitSource
from rco.core import gitread, imports, textio
from rco.ci import data_readers, fingerprint
from rco.core.modules import dir_of, glob_regex
from rco.core.output import Exit, counted
from rco.registry import LANGUAGES, lang_of, pick

if TYPE_CHECKING:  # rco.ci.passed is imported only when --passed is given
    from rco.ci.env import Env
    from rco.ci.passed import Passed
    from rco.core.config import Fingerprint, Readers

SCHEMA_TESTS = "rco.tests/1"
_TEST_DIRS = {"tests", "test"}
# a file under one of these is test data, never docs
_FIXTURE_DIRS = {"testdata", "test_data", "fixtures", "__tests__", "golden"}
_TEST_DATA_DIRS = _TEST_DIRS | _FIXTURE_DIRS
_DOC_DIRS = {"docs", "doc"}
_DOC_EXT = (".md", ".markdown", ".rst", ".adoc")
_DOC_NAMES = {"LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS", "CONTRIBUTORS"}
# test config and infra: a change here may change how every test runs
# Build and test config per language: a change here may change how every test runs, so
# it selects every test. A "*.x" entry is a suffix. A language with no entry must be in
# NO_BUILD_FILES (tests/test_affected.py walks every language in LANG_OF).
BUILD_FILES: dict[str, tuple[str, ...]] = {
    lang.name: lang.build_files for lang in LANGUAGES if lang.build_files is not None}
# languages whose files carry no build manifest
NO_BUILD_FILES = frozenset(lang.name for lang in LANGUAGES if lang.build_files is None)
_INFRA_NAMES = {"Makefile", "rco.toml"} | {
    n for names in BUILD_FILES.values() for n in names if "*" not in n}
_INFRA_SUFFIX = tuple(n[1:] for names in BUILD_FILES.values() for n in names
                      if n.startswith("*") and "*" not in n[1:])
_INFRA_GLOBS = tuple(n.split("*") for names in BUILD_FILES.values() for n in names
                     if "*" in n[1:])
_INFRA_PREFIX = ("jest.config.", "vitest.config.", "babel.config.")
_INFRA_DIRS = (".github/workflows/",)
# where a repo says how its tests run: read for each language's ci_infra rule
_CI_DIRS = (".github/workflows/", ".circleci/", ".buildkite/", ".gitlab-ci/")
_CI_NAMES = {".gitlab-ci.yml", "azure-pipelines.yml", "bitbucket-pipelines.yml", ".travis.yml",
             "Jenkinsfile", "Makefile", "justfile"}


def is_code(path: str) -> bool:
    return bool(lang_of(path))


def is_test(path: str) -> bool:
    lang = lang_of(path)
    return bool(lang) and pick(lang).is_test(path.split("/"))


def is_infra(path: str) -> bool:
    """Test config or infra: a change selects every test (`run_all`)."""
    parts = path.split("/")
    name = parts[-1]
    if _FIXTURE_DIRS & set(parts[:-1]) and not path.startswith(_INFRA_DIRS):
        return False  # a fixture repo's pyproject.toml is test data; a build file in test/ is not
    if path == "conftest.py" or name in _INFRA_NAMES or path.startswith(_INFRA_DIRS):
        return True
    if name.endswith(_INFRA_SUFFIX):
        return True
    if any(name.startswith(a) and name.endswith(b) for a, b in _INFRA_GLOBS):
        return True
    return name.startswith(_INFRA_PREFIX)


def is_ci(path: str) -> bool:
    """A CI config or top-level task file that says how the tests run."""
    return path.startswith(_CI_DIRS) or path in _CI_NAMES


@lru_cache(maxsize=None)
def _ci_rx(lang: str) -> "re.Pattern[bytes] | None":
    rx = pick(lang).ci_infra
    return re.compile(textio.encode_outside(rx)) if rx else None


def ci_infra(path: str, ci: bytes, head: Mapping[str, bytes]) -> str:
    """Why a change to path selects every test under its language's ci_infra rule, or ""."""
    lang = lang_of(path)
    rx = _ci_rx(lang) if lang else None
    if rx is None or _FIXTURE_DIRS & set(path.split("/")[:-1]):
        return ""
    m = rx.search(ci)
    if m:
        return f"the CI config or Makefile uses {textio.decode_outside(m.group(0))}"
    for t in sorted(head):
        if is_test(t) and (m := rx.search(head[t])):
            return f"{t} uses {textio.decode_outside(m.group(0))}"
    return ""


def unread_contract(path: str, rev: Mapping[str, set[str]]) -> bool:
    """A contract (rco.registry `contract`: .proto, .graphql) outside test data that no file of
    another language reaches through the import graph: its stubs are built where rco cannot see."""
    lang = lang_of(path)
    if not lang or not pick(lang).contract or _TEST_DATA_DIRS & set(path.split("/")[:-1]):
        return False
    seen, work = {path}, [path]
    while work:
        for q in rev.get(work.pop(), ()):
            if q in seen:
                continue
            ql = lang_of(q)
            if ql and not pick(ql).contract:
                return False
            seen.add(q)
            work.append(q)
    return True


def is_doc(path: str) -> bool:
    """Prose no test needs unless one names it: never a file under a test directory."""
    parts = path.split("/")
    name, dirs = parts[-1], set(parts[:-1])
    if dirs & _TEST_DATA_DIRS or is_code(path):
        return False
    return (name.lower().endswith(_DOC_EXT) or name.split(".")[0] in _DOC_NAMES
            or bool(dirs & _DOC_DIRS))


def _named(alt: bytes, rx: "re.Pattern[bytes]", text: bytes) -> list[bytes]:
    """rx.findall(text), once per run for the same names and text (branches of one plan
    scan the same files for the same changed names)."""
    from rco.core import memo
    return memo.cached("readers_named", (alt, text), lambda: rx.findall(text))


def readers_by_path(changed: Sequence[str], sources: Iterable[Mapping[str, bytes]],
                    paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    """Changed path -> code files whose text names its file name (not the file itself).

    A Python file names it only in code: a comment or docstring is prose.

    paths: every path in the repo. When another file shares the changed file's
    name (`docs/README.md` beside `README.md`), a reader must also name its
    directory next to the name (`docs/README.md`, `"docs" / "README.md"`), so
    code that names the root README does not read the one under docs/ (card 1410).
    """
    from rco.core.sources import Sources, paths_key
    srcs = list(sources)
    if srcs and all(isinstance(x, Sources) for x in srcs):  # kept by blob ids (card 1582)
        paths = list(paths)
        got = srcs[0].reader.like(NameReader).cached("readers_by_path",
                              [paths_key(changed), [x.key() for x in srcs], paths_key(paths)],
                              lambda: {p: list(r) for p, r in _readers_by_tokens(changed, srcs, paths).items()},
                              code=(__name__, "rco.ci.nodes"))
        return {p: tuple(r) for p, r in got.items()}
    return _readers_by_path(changed, srcs, paths)


_NAME_RUN = re.compile(rb"[\w.-]+")


def _python(path: str) -> bool:
    """A Python file: its readers are judged on its code text (card 1410)."""
    return path.endswith(".py")
_NAME_CHARS = re.compile(r"[\w.-]+", re.ASCII)


def _run_names(text: bytes) -> list[list[str]]:
    """Each distinct run of name characters as the names the readers regex can match at its
    start, longest first: the whole run, or a prefix the run continues with `.` then `.` or its
    end (`plan.py.` ends a sentence). The runs are ASCII, so they decode losslessly."""
    out: set[tuple[str, ...]] = set()
    for m in _NAME_RUN.finditer(text):
        r = m.group()
        names = [r] + [r[:k] for k in range(len(r) - 1, 0, -1)
                       if r[k:k + 1] == b"." and (k + 1 == len(r) or r[k + 1:k + 2] == b".")]
        out.add(tuple(textio.decode_outside(n) for n in names))
    return [list(t) for t in sorted(out)]


class NameReader(BaseReader):
    """The view of a file that readers_by_path needs: its name runs (_name_tokens).

    Also serves the composite rows keyed over the files it read (readers_by_path) and the
    directory check of a shared name (readers_in_dir), through cached()."""

    name = "name_tokens"
    code = (__name__, "rco.ci.nodes")

    def parts(self, sources, path):
        return [path, sources.blob(path)]

    def build(self, path, data):
        return _name_tokens(path, data)


def _name_tokens(path: str, text: bytes) -> dict:
    """What readers_by_path needs from one file, for any changed set (card 1592): the name runs
    of its text. The code runs of a Python file are a separate view (CodeNameReader), built
    only for a file whose raw runs name a changed file (card 1480)."""
    return {"raw": _run_names(text)}


class CodeNameReader(BaseReader):
    """The name runs of a Python file's code text: what readers_by_path scans in place of the
    raw runs when a comment or docstring could name a file (card 1410)."""

    name = "name_code_tokens"
    code = (__name__, "rco.ci.nodes")

    def parts(self, sources, path):
        return [path, sources.blob(path)]

    def build(self, path, data):
        text = code_text(data, written=not reads_repo(path, data)) or data
        return None if text == data else _run_names(text)


def _readers_by_tokens(changed: Sequence[str], sources, paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    """_readers_by_path from each file's name runs kept by blob id: a file is read only when
    the store lacks its runs, or to check a directory next to a name two files share."""
    from typing import cast
    from rco.core.sources import Sources
    paths = list(paths)
    names: dict[str, list[str]] = {}
    for p in changed:
        name = p.rsplit("/", 1)[-1]
        if not name.startswith("__"):
            names.setdefault(name, []).append(p)
    if not names:
        return {}
    if not all(_NAME_CHARS.fullmatch(n) for n in names):  # a name the runs cannot hold
        return _readers_by_path(changed, sources, paths)
    count: dict[str, int] = {}
    for q in paths:
        n = q.rsplit("/", 1)[-1]
        if n in names:
            count[n] = count.get(n, 0) + 1
    shared = {p for ps in names.values() for p in ps if "/" in p and count.get(p.rsplit("/", 1)[-1], 0) > 1}
    want = {n: n for n in names}
    seen: set[tuple[str, str]] = set()
    code = (__name__, "rco.ci.nodes")
    # (source, changed path, reader path, needs the directory check), in the order found
    hits: list[tuple[int, str, str, bool]] = []
    checks: dict[int, list[tuple[int, str, str]]] = {}  # source -> its (source, reader, changed) checks
    for si, src in enumerate(sources):
        todo = [p for p in src if (p, src.blob(p)) not in seen]
        seen.update((p, src.blob(p)) for p in todo)
        toks = cast("dict[str, dict]", src.reader.like(NameReader).get(src, todo))
        # only a file whose raw runs name a changed file can be its reader: build the code
        # runs of those Python files alone, in one batch, not of every Python file (card 1480)
        cand = [path for path in todo
                if any(c in want for run in toks[path]["raw"] for c in run)]
        py = [path for path in cand if _python(path)]
        # a later run with another changed set can make any Python file whose raw runs name a
        # repo file name its reader: while this run holds its bytes (a cold read of its name
        # runs), keep its code runs too, in the same batch, so that later run reads no
        # unchanged blob (card 1480)
        if isinstance(src, Sources):
            base = {q.rsplit("/", 1)[-1] for q in paths} | set(names)
            py += [path for path in todo if _python(path) and path not in py and path in src._data
                   and any(n in base for run in toks[path]["raw"] for n in run)]
        code_runs = cast("dict[str, list | None]", src.reader.like(CodeNameReader).get(src, py)) if py else {}
        for path in cand:
            raw = toks[path]["raw"]
            runs = code_runs[path] if code_runs.get(path) is not None else raw
            hit = {next(c for c in run if c in want) for run in runs if any(c in want for c in run)}
            for m in hit:
                for p in names[want[m]]:
                    if p == path:
                        continue
                    hits.append((si, p, path, p in shared))
                    if p in shared:
                        checks.setdefault(si, []).append((si, path, p))
    # every directory check in one batch per source, not one cached() per pair (card 1601);
    # same view, key parts and code
    ok: dict[tuple[int, str, str], object] = {}
    for si, ks in checks.items():
        src = sources[si]
        ok.update(src.reader.views(
            "readers_in_dir", {k: [k[1], src.blob(k[1]), k[2]] for k in ks},
            lambda k, src=src: _in_dir_names(k[1], src[k[1]], k[2]), code=code,
            prefetch=lambda miss, src=src: src.fetch([k[1] for k in miss])
            if isinstance(src, Sources) else None))
    found: dict[str, set[str]] = {}
    for si, p, path, checked in hits:
        if checked and not ok[(si, path, p)]:
            continue
        found.setdefault(p, set()).add(path)
    return {p: tuple(sorted(r)) for p, r in sorted(found.items())}


def _in_dir_names(path: str, text: bytes, p: str) -> bool:
    """Whether the text a reader scans names p's directory next to its file name (card 1410)."""
    if _python(path):
        text = code_text(text, written=not reads_repo(path, text)) or text
    rx = re.compile(rb"(?<![\w.-])" + re.escape(textio.encode_outside(p.rsplit("/", 2)[-2]))
                    + rb"[^\w\n]{1,8}" + re.escape(textio.encode_outside(p.rsplit("/", 1)[-1])) + rb"(?![\w-])")
    return rx.search(text) is not None


def _readers_by_path(changed: Sequence[str], sources: Iterable[Mapping[str, bytes]],
                     paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    names: dict[str, list[str]] = {}
    for p in changed:
        name = p.rsplit("/", 1)[-1]
        if not name.startswith("__"):  # __init__.py and the like are named everywhere
            names.setdefault(name, []).append(p)
    if not names:
        return {}
    alt = b"|".join(re.escape(textio.encode_outside(n)) for n in sorted(names, key=len, reverse=True))
    # bounded so `a.sh` does not match `data.sh` or `a.sh.bak`; a trailing `.` ends a sentence
    rx = re.compile(rb"(?<![\w.-])(" + alt + rb")(?!\.?[\w-])")
    count: dict[str, int] = {}
    for q in paths:
        n = q.rsplit("/", 1)[-1]
        if n in names:
            count[n] = count.get(n, 0) + 1
    in_dir = {p: re.compile(rb"(?<![\w.-])" + re.escape(textio.encode_outside(p.rsplit("/", 2)[-2]))
                            + rb"[^\w\n]{1,8}" + re.escape(textio.encode_outside(p.rsplit("/", 1)[-1])) + rb"(?![\w-])")
              for ps in names.values() for p in ps if "/" in p and count.get(p.rsplit("/", 1)[-1], 0) > 1}
    found: dict[str, set[str]] = {}
    seen: set[tuple[str, bytes]] = set()  # base and head share most files: scan each once
    for src in sources:
        for path, text in src.items():
            if (path, text) in seen:
                continue
            seen.add((path, text))
            if path.endswith(".py") and rx.search(text):
                # a comment or docstring naming it is prose; in a file that builds no path
                # inside the repo, a dict key (a fixture tree) or a name joined onto a
                # parameter (`tmp_path / "README.md"`) is a file it writes (card 1410)
                text = code_text(text, written=not reads_repo(path, text)) or text
            for m in set(_named(alt, rx, text)):
                for p in names[textio.decode_outside(m)]:
                    if p != path and (p not in in_dir or in_dir[p].search(text)):
                        found.setdefault(p, set()).add(path)
    return {p: tuple(sorted(r)) for p, r in sorted(found.items())}


def scanners(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    """Changed path -> Python files that walk or glob a repo directory it lies in (card 1410).

    A test that scans the tree (`SRC.rglob("*.py")`) reads a new module it never
    names or imports; see rco.ci.nodes.tree_scans.
    """
    from rco.core.sources import Sources
    if isinstance(sources, Sources):  # each file's scans kept by its blob id (card 1592)
        got = tree_scans_in(sources, [p for p in sources if _python(p)])
        scans = {p: v for p, v in got.items() if v}
        found: dict[str, tuple[str, ...]] = {}
        for p in changed:
            rs = tuple(sorted(f for f, sc in scans.items() if f != p and scanned(p, sc)))
            if rs:
                found[p] = rs
        return found
    return _scanners(changed, sources)


def _scanners(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    from rco.core import memo
    # a file's scans depend on its text and on which repo paths its imports name (`pkg.__file__`),
    # so the branches of one plan, whose path sets mostly agree, share one answer per file
    fp = hashlib.sha1(textio.key_bytes("\0".join(sorted(sources)))).digest()
    scans = {path: s for path, text in sources.items() if path.endswith(".py")
             and (s := memo.cached("tree_scans", (path, text, fp),
                                   lambda path=path, text=text: tree_scans(path, text, sources)))}
    found: dict[str, tuple[str, ...]] = {}
    for p in changed:
        rs = tuple(sorted(f for f, s in scans.items() if f != p and scanned(p, s)))
        if rs:
            found[p] = rs
    return found


@dataclass(frozen=True, slots=True)
class Selection:
    files: tuple[str, ...]
    tests: tuple[str, ...]
    run_all: bool
    reasons: tuple[str, ...]
    by_path: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> code files naming it
    docs: tuple[str, ...] = ()  # changed docs no code file names: they select nothing
    scans: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> files that walk its directory
    why: tuple[tuple[str, str], ...] = ()  # selected test file -> how it reaches a change (card 1414)
    declared: tuple[tuple[str, str], ...] = ()  # test file -> the [[tests.readers]] rule that names it


@dataclass(frozen=True, slots=True)
class Affected:
    base: str
    head: str
    changed: tuple[str, ...]
    files: tuple[str, ...]  # changed files plus everything that imports them, transitively
    tests: tuple[str, ...]  # selected test files that exist at HEAD
    run_all: bool
    reasons: tuple[str, ...]  # why run_all, one line per path
    all_tests: tuple[str, ...] = ()  # every test file at HEAD (what run_all means)
    by_path: tuple[tuple[str, tuple[str, ...]], ...] = ()
    docs: tuple[str, ...] = ()
    nodes: tuple[str, ...] = ()  # pytest node IDs for the selected tests (card 1410)
    whole: tuple[tuple[str, str], ...] = ()  # test file -> why it runs whole, not by function
    scans: tuple[tuple[str, tuple[str, ...]], ...] = ()  # changed path -> files that walk its directory
    passed: "Passed | None" = None  # --passed: the green tree used as base (rco.ci.passed)
    why: tuple[tuple[str, str], ...] = ()  # selected test file or node ID -> why (card 1414)
    cautious: bool = False  # selected with --cautious (widened where unsure)
    fingerprint: "fingerprint.Result | None" = None  # narrowed by [[tests.fingerprint]]

    @property
    def select(self) -> str:
        """What a CI job runs: "all" tests, the listed "tests", or "none"."""
        return "all" if self.run_all else "tests" if self.tests else "none"


def _reverse(graphs: Iterable[Mapping[str, tuple[str, ...]]]) -> dict[str, set[str]]:
    rev: dict[str, set[str]] = {}
    for g in graphs:
        for src, targets in g.items():
            for t in targets:
                rev.setdefault(t, set()).add(src)
    return rev


def _package_mates(graphs: Iterable[Mapping[str, tuple[str, ...]]]) -> dict[str, set[str]]:
    """File -> the other files of its package, for a language whose files of one
    directory compile as one package (`package_scope`: Go). A Go test file sees
    every name its package declares with no import, so a change to any file of
    the package reaches it (card 1425: the Go fixture selected nothing)."""
    dirs: dict[tuple[str, str], set[str]] = {}
    for g in graphs:
        for p in g:
            lang = lang_of(p)
            if lang and pick(lang).package_scope:
                dirs.setdefault((lang, dir_of(p)), set()).add(p)
    return {p: files - {p} for files in dirs.values() for p in files}


def inert_manifests(changed: Sequence[str], be: Sequence[gitread.Entry], he: Sequence[gitread.Entry],
                    texts: Sequence[Mapping[str, bytes]], reader: BaseReader) -> frozenset[str]:
    """The changed manifests (pyproject.toml, Cargo.toml, package.json, composer.json) whose change
    touches only metadata keys (data_readers.inert_change). The verdict is kept by the two blob
    ids, so a warm run reads neither; a manifest the code sources hold is not read again."""
    names = data_readers.METADATA_MANIFESTS
    cand = [p for p in changed if p.rsplit("/", 1)[-1] in names]
    if not cand:
        return frozenset()
    blobs = ({e.path: e.blob for e in be}, {e.path: e.blob for e in he})
    cand = [p for p in cand if p in blobs[0] and p in blobs[1]]
    data: dict[str, bytes] = {}

    def prefetch(items: list) -> None:  # the manifests the code sources do not hold: one batch
        data.update(reader.read([blobs[i][p] for p in items for i in (0, 1) if p not in texts[i]]))

    def build(p: str) -> bool:
        got = [texts[i][p] if p in texts[i] else data[blobs[i][p]] for i in (0, 1)]
        return data_readers.inert_change(p, got[0], got[1])

    verdicts = reader.views("inert_manifest", {p: [p, blobs[0][p], blobs[1][p]] for p in cand}, build,
                            (data_readers.__name__,), prefetch)
    return frozenset(p for p, v in verdicts.items() if v)


def selection(changed: Sequence[str], head_paths: Sequence[str],
              graphs: Sequence[Mapping[str, tuple[str, ...]]], ignore: Sequence[str] = (),
              sources: Sequence[Mapping[str, bytes]] = (), ci: bytes = b"",
              readers: Sequence["Readers"] = (), inert: frozenset[str] = frozenset()) -> Selection:
    """Select tests for changed paths; pure, for tests. sources: code text read by path;
    ci: the CI config and Makefile text at HEAD (is_ci); readers: [[tests.readers]] and inert:
    manifests with a metadata-only change (card 1626)."""
    pats = [glob_regex(g) for g in ignore]
    kept = [p for p in changed if not any(r.fullmatch(p) for r in pats)]
    rev = _reverse(graphs)
    by_path = readers_by_path(kept, sources, head_paths)
    scans = scanners(kept, sources[-1]) if sources else {}
    # a glob or a file-kind scan reads a data file: it stands in for the file's readers (card 1626)
    vouched = data_readers.vouching_readers(kept, sources[-1]) if sources else {}
    for p, rs in vouched.items():
        scans[p] = tuple(sorted({*scans.get(p, ()), *rs}))
    at_head = set(head_paths)
    head_tests = sorted(t for t in at_head if is_test(t))
    tests: set[str] = set()
    reasons, docs = [], []
    work = [p for p in kept if is_code(p)]
    # how each file was reached: (the file it was reached from, or "", and the root reason)
    via: dict[str, tuple[str, str]] = {p: ("", "changed") for p in work}
    conf: dict[str, str] = {}
    declared: dict[str, str] = {}
    for p in kept:
        for r in by_path.get(p, ()):
            via.setdefault(r, ("", f"names {p} by path"))
        for r in vouched.get(p, ()):
            via.setdefault(r, ("", f"globs for {p}"))
        for r in scans.get(p, ()):
            via.setdefault(r, ("", f"walks the directory of {p}"))
        work.extend(by_path.get(p, ()))
        work.extend(scans.get(p, ()))  # only adds: a scan cannot vouch for a file's other readers
        name = p.rsplit("/", 1)[-1]
        infra = is_infra(p) and p not in inert
        # a declared reader never narrows test config or infra, nor rco.toml itself
        decl, dtests, problem = ((False, set(), "") if infra or p == "rco.toml"
                                 else data_readers.declared_tests(p, readers, head_tests))
        if infra:
            reasons.append(f"{p}: test config or infra, so every test may see it")
        elif problem:
            reasons.append(f"{p}: {problem}, so its readers are unknown")
        elif decl:
            tests |= dtests
            declared.update({t: f"{p} is declared read by it ([[tests.readers]])" for t in dtests})
            conf.update(declared)
        elif name == "conftest.py":
            d = dir_of(p)
            under = {t for t in at_head if is_test(t) and (d == "." or t.startswith(d + "/"))}
            tests |= under
            conf.update({t: f"{p} over it changed" for t in under})
        elif why := ci_infra(p, ci, sources[-1] if sources else {}):
            reasons.append(f"{p}: {why}, so {pick(lang_of(p)).ci_infra_why}")
        elif unread_contract(p, rev):
            reasons.append(f"{p}: a contract no code of another language reaches, so its generated code's "
                           "readers are unknown")
        elif is_code(p) or p in by_path or p in vouched:
            pass
        elif is_doc(p):
            if p not in scans:
                docs.append(p)
        else:
            reasons.append(f"{p}: not code and no code file names it, so its readers are unknown")
    package = _package_mates(graphs)
    seen: set[str] = set()
    while work:
        p = work.pop()
        if p in seen:
            continue
        seen.add(p)
        for q in sorted((rev.get(p, set()) | package.get(p, set())) - seen):
            via.setdefault(q, (p, ""))
            work.append(q)
    tests |= {p for p in seen if is_test(p) and p in at_head}
    why = {t: _why(t, via) if t in seen else conf[t] for t in tests}
    return Selection(tuple(sorted(seen)), tuple(sorted(tests)), bool(reasons),
                     tuple(sorted(reasons)), tuple(by_path.items()), tuple(sorted(docs)),
                     tuple(scans.items()), tuple(sorted(why.items())), tuple(sorted(declared.items())))


def _why(test: str, via: Mapping[str, tuple[str, str]]) -> str:
    """How a selected test reaches a change: `changed`, or the files it reaches
    through, by import or package, ending at the changed file and why it counts."""
    chain, cur = [], test
    while (step := via[cur])[0] and step[0] not in chain and step[0] != test:
        cur = step[0]
        chain.append(cur)
    root = via[cur][1]
    return root if not chain else f"reaches {' -> '.join(chain)} ({root})"


def select(changed: Sequence[str], head_paths: Sequence[str],
           graphs: Sequence[Mapping[str, tuple[str, ...]]],
           ignore: Sequence[str] = (), sources: Sequence[Mapping[str, bytes]] = (),
           ci: bytes = b"") -> tuple[tuple[str, ...], tuple[str, ...], bool, tuple[str, ...]]:
    """(files, tests, run_all, reasons) for changed paths; pure, for tests. ci is
    forwarded to selection(): without it a language's ci_infra rule never sees the CI text."""
    s = selection(changed, head_paths, graphs, ignore, sources, ci)
    return s.files, s.tests, s.run_all, s.reasons


def _select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans, head_paths, cautious,
                  declared):
    """select_nodes, kept by the blob ids of both source sets and every input that is not text
    (card 1582): a warm run of the same change reads no file."""
    import hashlib
    from rco.core.sources import Sources, paths_key
    if not (isinstance(base_src, Sources) and isinstance(head_src, Sources)):
        return select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans,
                            head_paths, cautious, declared)
    rest = hashlib.sha256(textio.key_bytes(repr([sorted(kept), list(tests), list(files),
                                                 sorted((k, sorted(v)) for k, v in rev.items()),
                                                 sorted(by_path.items()), sorted(scans.items()),
                                                 cautious, sorted(declared.items())]))).hexdigest()

    def compute() -> dict:
        n = select_nodes(kept, tests, files, base_src, head_src, rev, by_path, scans,
                         head_paths, cautious, declared)
        return {"nodes": list(n.nodes), "whole": [list(w) for w in n.whole],
                "why": [list(w) for w in n.why]}

    got = head_src.reader.cached("select_nodes", [rest, base_src.key(), head_src.key(), paths_key(head_paths)],
                          compute, code=(__name__, "rco.ci.nodes"))
    return Nodes(tuple(got["nodes"]), tuple(tuple(w) for w in got["whole"]),
                 tuple(tuple(w) for w in got["why"]))


def _code_sources(repo: Path, entries: tuple[gitread.Entry, ...]):
    from rco.core.edges import is_manifest
    from rco.core.sources import Sources
    ents = [e for e in entries if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
            and (is_code(e.path) or is_manifest(e.path))]
    return [e.path for e in entries], Sources(repo, ents)  # read on first use (card 1582)


class CiTextReader(BaseReader):
    """The view of the CI config files of one revision: their joined text as hex, kept by their blob ids."""

    name = "ci_text"
    code = (__name__,)


def ci_text(repo: Path, entries: Sequence[gitread.Entry]) -> bytes:
    """The text of every CI config and top-level task file (is_ci) in entries, the
    HEAD text each language's ci_infra rule reads."""
    ents = [e for e in entries if is_ci(e.path)
            and e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    if not ents:
        return b""
    from typing import cast
    reader = CiTextReader(GitSource(repo))

    def compute() -> str:
        data = reader.read([e.blob for e in ents])  # through the content source
        return b"\n".join(data[e.blob] for e in ents).hex()

    # kept by the CI files' blob ids (card 1582): a warm run reads none of them
    return bytes.fromhex(cast("str", reader.cached(reader.name, [[[e.path, e.blob] for e in ents]], compute,
                                                  code=reader.code)))


def affected(repo: Path, base: str | None, head: str | None, snapshot: str | None = None,
             ignore: Sequence[str] = (), passed: Sequence[str] | None = None,
             env: "Env | None" = None, cautious: bool = False,
             fingerprints: Sequence["Fingerprint"] = (),
             readers: Sequence["Readers"] = ()) -> Affected:
    """Tests for BASE..HEAD. With passed (records of trees already tested green,
    rco.ci.passed), the diff starts at the nearest green tree instead of BASE:
    none when HEAD's tree passed, BASE when no record is usable. Only records
    from env (default: this run's, rco.ci.env.detect) count."""
    from rco.core import memo
    if not memo.active():  # base and head are mostly the same blobs: parse each once
        with memo.scope():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:  # one facts store for the run: the cut modules and edges kept by blob
        with facts_scope():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    facts = facts_active()
    if not facts.in_batch():  # one commit for the run's puts, not one per file
        with facts.batch():
            return affected(repo, base, head, snapshot, ignore, passed, env, cautious, fingerprints,
                            readers)
    from rco.core.diff import changed_paths, resolve_range
    t0 = time.perf_counter()
    base_sha, head_sha = resolve_range(repo, base, head, snapshot)
    green = None
    fp = None
    if passed is not None:
        from rco.ci.passed import choose
        green = choose(repo, head_sha, passed, env)
        if green.tree:
            base_sha = green.tree
    be, he = gitread.ls_tree(repo, base_sha), gitread.ls_tree(repo, head_sha)
    changed = changed_paths(be, he)
    graphs, texts = [], []
    for ents in (be, he):
        paths, sources = _code_sources(repo, ents)
        graphs.append(imports.file_graph(paths, sources, local=True))
        texts.append(sources)
    head_paths = [e.path for e in he]
    s = selection(changed, head_paths, graphs, ignore, texts, ci_text(repo, he), readers,
                  inert_manifests(changed, be, he, texts, texts[1].reader))
    all_tests = tuple(sorted(p for p in head_paths if is_test(p)))
    if s.run_all:
        sel = Nodes(all_tests, ())
    else:
        pats = [glob_regex(g) for g in ignore]
        kept = [p for p in changed if not any(r.fullmatch(p) for r in pats)]
        sel = _select_nodes(kept, s.tests, s.files, texts[0], texts[1], _reverse(graphs),
                            dict(s.by_path), dict(s.scans), head_paths, cautious,
                            dict(s.declared))
        if cautious:
            sel = _cover_tests(sel, s.tests)
        elif fingerprints:
            fp = fingerprint.compare(fingerprints, repo, base_sha, head_sha, kept, set(all_tests),
                                     texts[0], texts[1])
            if fp is not None:
                sel = _by_fingerprint(sel, fp, texts[1], all_tests)
    # the direct set: a test file runs only for the tests in it that reach the change;
    # cautious (and run_all) keeps every file the import graph picked
    picked = {n.split("::", 1)[0] for n in sel.nodes}
    tests = s.tests if s.run_all or cautious else tuple(
        sorted({t for t in s.tests if t in picked} | (picked & set(all_tests))))
    why = () if s.run_all else tuple(sorted({**dict(s.why), **dict(sel.why)}.items()))
    if s.run_all:
        textio.Output.stderr(f"rco tests: {counted(len(changed), 'changed file')}, {counted(len(all_tests), 'test')} (run all) in {time.perf_counter() - t0:.3f}s")
    else:
        textio.Output.stderr(f"rco tests: {counted(len(changed), 'changed file')}, {counted(len(tests), 'test')}, {counted(len(sel.nodes), 'node')} in {time.perf_counter() - t0:.3f}s")
    from rco.core.record import note_tests
    note_tests(len(tests) if not s.run_all else len(all_tests), len(all_tests),
               s.run_all, s.reasons[0] if s.run_all and s.reasons else None)
    return Affected(base_sha, head_sha, tuple(changed), s.files, tests, s.run_all, s.reasons,
                    all_tests, s.by_path, s.docs, sel.nodes, sel.whole, s.scans, green, why, cautious,
                    fp)


def _by_fingerprint(sel: Nodes, fp: "fingerprint.Result", texts: Mapping[str, bytes],
                    all_tests: Sequence[str]) -> Nodes:
    """The selection narrowed by an output fingerprint (rco.ci.fingerprint), with the
    shared code's own tests always in it."""
    nodes = fingerprint.narrow(fp, sel.nodes, texts)
    pats = [glob_regex(g) for g in fp.own]
    files = {n.split("::", 1)[0] for n in nodes}
    own = [t for t in all_tests if t not in files and any(r.fullmatch(t) for r in pats)]
    keep = set(nodes) | set(own)
    why = "the shared code's own tests (fingerprint)"
    return Nodes((*nodes, *own), (*((t, w) for t, w in sel.whole if t in keep), *((t, why) for t in own)),
                 tuple((k, v) for k, v in sel.why if k in keep or k.split("::", 1)[0] in files))


def _cover_tests(sel: Nodes, tests: Sequence[str]) -> Nodes:
    """Every selected test file runs: one no node reached (a class attribute,
    a module-level pytestmark) runs whole, so `--list` never drops it and a
    job never goes green on zero tests for a change it was told to test."""
    seen = {n.split("::", 1)[0] for n in sel.nodes}
    missing = [t for t in tests if t not in seen]
    if not missing:
        return sel
    why = "selected, but no test function in it reached the change"
    return Nodes((*sel.nodes, *missing), (*sel.whole, *((t, why) for t in missing)), sel.why)


@dataclass(frozen=True)
class AffectedReport:
    result: Affected
    as_list: bool = False

    def to_obj(self) -> dict:
        r = self.result
        obj = {"schema": SCHEMA_TESTS, "base": r.base, "head": r.head,
                "changed": list(r.changed), "files": list(r.files), "tests": list(r.tests),
                "all_tests": list(r.all_tests),
                "run_all": r.run_all, "reasons": list(r.reasons), "select": r.select,
                "by_path": {p: list(rs) for p, rs in r.by_path}, "docs": list(r.docs),
                "nodes": list(r.nodes), "whole": dict(r.whole),
                "scans": {p: list(rs) for p, rs in r.scans}, "why": dict(r.why),
                "cautious": r.cautious,
                "fingerprint": None if r.fingerprint is None else {
                    "keys": list(r.fingerprint.keys), "changed": list(r.fingerprint.changed)}}
        if r.passed is not None:
            obj["passed"] = r.passed.to_obj()
        return obj

    def to_markdown(self) -> str:
        r = self.result
        if self.as_list:  # one node ID per line: `pytest $(rco tests --list)` or `pytest @FILE`
            return "".join(f"{p}\n" for p in r.nodes) or "\n"
        out = [f"# rco tests {r.base[:12]}..{r.head[:12]}", ""]
        if r.passed is not None:
            out += [f"Already passed: {r.passed.mode} ({r.passed.reason}).", ""]
        if r.run_all:
            out += ["**Run all tests.** The import graph cannot see who reads:", ""]
            out += [f"- {x}" for x in r.reasons] + [""]
        elif not r.tests:
            out += ["**No tests needed.** Every change is ignored or docs no code file names.", ""]
        out += [f"## Tests ({len(r.tests)})", ""]
        out += [f"- `{t}`" for t in r.tests] or ["- none"]
        if not r.run_all:
            out += ["", f"## Test nodes ({len(r.nodes)})", ""]
            out += [f"- `{n}`" for n in r.nodes] or ["- none"]
            if r.whole:
                out += ["", f"## Whole file ({len(r.whole)})", ""]
                out += [f"- `{p}`: {why}" for p, why in r.whole]
        if r.by_path:
            out += ["", f"## Read by path ({len(r.by_path)})", ""]
            out += [f"- `{p}`: named in " + ", ".join(f"`{x}`" for x in rs) for p, rs in r.by_path]
        if r.scans:
            out += ["", f"## In a scanned directory ({len(r.scans)})", ""]
            out += [f"- `{p}`: walked by " + ", ".join(f"`{x}`" for x in rs) for p, rs in r.scans]
        if r.docs:
            out += ["", f"## Docs, no tests ({len(r.docs)})", ""]
            out += [f"- `{p}`" for p in r.docs]
        out += ["", f"## Changed ({len(r.changed)})", ""]
        out += [f"- `{p}`" for p in r.changed] or ["- none"]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK
