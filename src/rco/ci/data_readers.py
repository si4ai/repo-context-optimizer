"""Readers of non-code data and config files that rco.ci.affected cannot see by name (card 1626).

A changed data file (.txt, .json, .tsv, .csv, .yaml, .toml ...) selects the code files that read it:

- by path: a code file whose text names the file (rco.ci.affected.readers_by_path);
- by glob: a code file that holds a glob literal the file matches ("verify/*.json",
  "**/*.tsv"). Any language except Python, whose walks and globs rco.ci.nodes.tree_scans
  resolve through the AST. The scan reads each file once: the literals are kept by blob id;
- by a Python scan whose pattern names a kind of file ("*.json"), not every file ("*");
- by a declaration in rco.toml: [[tests.readers]] names the tests that read some paths, or
  none (a file only a CI job reads).

A file with none of these keeps the full-suite fallback, with the reason and the way out.
A manifest change that touches only metadata keys (version, description, authors, urls ...)
is a data file too: inert_change.
"""
from __future__ import annotations

import json
import re
import tomllib
from typing import Any, Iterable, Mapping, Sequence

from rco.core import textio
from rco.core.modules import glob_regex
from rco.core.reader import BaseReader
from rco.registry import lang_of, pick

# a quoted string that can be a path glob: no space, no backslash, no regex anchors
_QUOTED = re.compile(rb"([\"'`])([A-Za-z0-9_./*?{},@+~:-]{3,200})\1")
# a shell glob is bare: for f in verify/*.json
_BARE = re.compile(rb"(?<![A-Za-z0-9_/.*$-])([A-Za-z0-9_./-]*\*[A-Za-z0-9_./*-]*)")
_MAX_ALTS = 16


def glob_literals(text: bytes, shell: bool = False) -> list[str]:
    """The strings of text that read as a path glob (a * and a dot or a slash), sorted: the
    quoted ones, and in a shell script the bare ones too. A "glob:" prefix (Java PathMatcher) is dropped."""
    if b"*" not in text:
        return []
    out = {textio.decode_outside(m.group(2)).removeprefix("glob:") for m in _QUOTED.finditer(text)}
    if shell:
        out |= {textio.decode_outside(m.group(1)) for m in _BARE.finditer(text)}
    return sorted(s for s in out if "*" in s and ("." in s or "/" in s) and s.strip("*/."))


def _bare(path: str) -> bool:
    """Whether the language of path writes globs with no quotes (rco.registry bare_globs)."""
    lang = lang_of(path)
    return bool(lang) and pick(lang).bare_globs


class GlobReader(BaseReader):
    """The view of a file that readers_by_glob needs: its glob literals, kept by blob id."""

    name = "glob_literals"
    code = (__name__,)

    def parts(self, sources, path):
        return [path, sources.blob(path)]

    def build(self, path, data):
        return glob_literals(data, _bare(path))


def _expand(glob: str) -> list[str]:
    """glob with each {a,b} group (not nested) spelled out, at most _MAX_ALTS globs."""
    outs = [glob]
    while any("{" in g for g in outs) and len(outs) <= _MAX_ALTS:
        nxt: list[str] = []
        for g in outs:
            m = re.search(r"\{([^{}]*)\}", g)
            if not m:
                nxt.append(g)
                continue
            nxt.extend(g[:m.start()] + alt + g[m.end():] for alt in m.group(1).split(","))
        outs = nxt
    return [g for g in outs if "{" not in g][:_MAX_ALTS]


def sees(glob: str, path: str) -> bool:
    """Whether a glob literal reaches path. A literal is relative to a directory the text does
    not say, so it may match a path from any directory level down: "*.tsv" sees "a/b/c.tsv",
    "verify/*.json" sees "x/verify/y.json" (it can select too much, not too little)."""
    parts = path.split("/")
    for g in _expand(glob.removeprefix("./").lstrip("/")):
        rx = glob_regex(g)
        if any(rx.match("/".join(parts[i:])) for i in range(len(parts))):
            return True
    return False


def readers_by_glob(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    """Changed non-code path -> code files (not Python) holding a glob literal that sees it."""
    from rco.core.sources import Sources
    want = [p for p in changed if not lang_of(p)]
    files = [f for f in sources if lang_of(f) and not f.endswith(".py")]
    if not want or not files:
        return {}
    got: Mapping[str, Any]
    if isinstance(sources, Sources):
        got = sources.reader.like(GlobReader).get(sources, files)
    else:
        got = {f: glob_literals(sources[f], _bare(f)) for f in files}
    found: dict[str, tuple[str, ...]] = {}
    for p in want:
        rs = tuple(sorted(f for f, lits in got.items() if f != p and any(sees(g, p) for g in lits)))
        if rs:
            found[p] = rs
    return found


def _specific(pattern: str) -> bool:
    """A scan pattern that names a kind of file ("*.json"), not every file ("*")."""
    return bool(re.sub(r"[*?\[\]]", "", pattern))


def readers_by_scan(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    """Changed non-code path -> Python files whose walk or glob of its directory has a file-kind
    pattern it matches (rco.ci.nodes.tree_scans). A walk of every file ("*") does not count."""
    from rco.ci.nodes import scanned, tree_scans_in
    want = [p for p in changed if not lang_of(p)]
    files = [f for f in sources if f.endswith(".py")]
    if not want or not files:
        return {}
    got = tree_scans_in(sources, files)
    found: dict[str, tuple[str, ...]] = {}
    for p in want:
        rs = tuple(sorted(f for f, sc in got.items()
                          if f != p and any(_specific(s.pattern) for s in scanned(p, sc))))
        if rs:
            found[p] = rs
    return found


def vouching_readers(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    """Changed non-code path -> the code files that read it by a glob or a file-kind scan.
    Unlike a walk of every file, these stand in for the path's readers: the path is not unknown."""
    out: dict[str, set[str]] = {}
    for found in (readers_by_glob(changed, sources), readers_by_scan(changed, sources)):
        for p, rs in found.items():
            out.setdefault(p, set()).update(rs)
    return {p: tuple(sorted(rs)) for p, rs in sorted(out.items())}


def declared_tests(path: str, rules: Iterable[Any], tests_at_head: Iterable[str]) -> tuple[bool, set[str], str]:
    """(declared, tests, problem) for a changed path under the [[tests.readers]] rules of rco.toml.

    declared: a rule's paths match. tests: the test files at HEAD its tests globs match. problem:
    a rule that names tests, none of which exist at HEAD (the full suite runs instead)."""
    rules = [r for r in rules if any(glob_regex(g).match(path) for g in r.paths)]
    if not rules:
        return False, set(), ""
    at_head = list(tests_at_head)
    got: set[str] = set()
    for r in rules:
        hit = {t for t in at_head if any(glob_regex(g).match(t) for g in r.tests)}
        if r.tests and not hit:
            return True, set(), f"[[tests.readers]] names {', '.join(r.tests)} but no such test exists"
        got |= hit
    return True, got, ""


# metadata keys, by manifest name: a change that only touches these cannot change how the
# tests build or run (the dependency, build, script and tool tables stay compared)
_INERT: dict[str, tuple[str, ...]] = {
    "pyproject.toml": tuple(f"project.{k}" for k in (
        "version", "description", "authors", "maintainers", "urls", "keywords", "classifiers",
        "readme", "license", "license-files")),
    "Cargo.toml": tuple(f"package.{k}" for k in (
        "version", "description", "authors", "license", "license-file", "repository", "homepage",
        "documentation", "readme", "keywords", "categories")),
    "package.json": ("version", "description", "author", "contributors", "license", "repository",
                     "homepage", "bugs", "keywords", "funding"),
    "composer.json": ("version", "description", "keywords", "homepage", "authors", "license",
                      "support", "funding"),
}


METADATA_MANIFESTS = frozenset(_INERT)


def _parse(name: str, data: bytes) -> Any:
    text = textio.decode_outside(data)
    return tomllib.loads(text) if name.endswith(".toml") else json.loads(text)


def _drop(doc: Any, dotted: str) -> None:
    keys = dotted.split(".")
    for k in keys[:-1]:
        doc = doc.get(k) if isinstance(doc, dict) else None
    if isinstance(doc, dict):
        doc.pop(keys[-1], None)


def inert_change(path: str, base: bytes, head: bytes) -> bool:
    """Whether a manifest change touches only metadata keys (_INERT): its text differs, both
    parse, and they are equal once those keys are dropped. Anything else (a dependency, a
    build table, a script, a tool table, a file that does not parse) is not inert."""
    name = path.rsplit("/", 1)[-1]
    keys = _INERT.get(name)
    if keys is None or base == head:
        return False
    try:
        a, b = _parse(name, base), _parse(name, head)
    except ValueError:  # tomllib and json errors are ValueErrors
        return False
    for doc in (a, b):
        for k in keys:
            _drop(doc, k)
    return a == b
