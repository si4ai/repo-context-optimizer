"""path classes behind `rco tests`: code, test, infra, CI config, contract and docs paths (split from ci/affected.py, card 1619)."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Mapping

from rco.core import textio
from rco.registry import LANGUAGES, lang_of, pick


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


def _python(path: str) -> bool:
    """A Python file: its readers are judged on its code text (card 1410)."""
    return path.endswith(".py")
