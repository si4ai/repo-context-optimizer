"""Include edges of one C or C++ file, and the repo facts they need (rules in rco.lang.c)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.c.extract import C_EXT, C_HEADER_EXT, C_SOURCE_EXT
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _common_dirs
from rco.lang.resolve_path import join_dir
from rco.lang.spec import matches_test

# a C or C++ test file (rco.registry's is_test for the language)
TEST_PATTERNS = ("stemprefix:test_", "stemsuffix:_test", "stemsuffix:-test", "stemsuffix:_tests",
                 "stemsuffix:_unittest", "stemsuffix:Test", "stemsuffix:Tests")
_CMAKE_CMD = re.compile(r"\b(?P<cmd>[A-Za-z_]\w*)\s*\((?P<args>[^()]*(?:\([^()]*\)[^()]*)*)\)")
_CMAKE_SET = re.compile(r"\bset\s*\(\s*(?P<var>\w+)(?P<vals>[^()]*)\)", re.I)
_CMAKE_VAR = re.compile(r"\$\{(\w+)\}")

MANIFESTS = ("CMakeLists.txt", "Makefile", "GNUmakefile", "makefile", "meson.build")
MANIFEST_SUFFIXES = (".cmake", ".mk")

_INCLUDE = re.compile(r'^[ \t]*#[ \t]*(?:include|include_next|import)[ \t]*(?P<q>[<"])(?P<spec>[^>"\n]+)[>"]', re.M)
_CMAKE_CALL = re.compile(r"\b(?:include_directories|target_include_directories)\s*\((?P<args>[^()]*(?:\([^()]*\)[^()]*)*)\)",
                         re.I)
_CMAKE_KW = frozenset({"SYSTEM", "BEFORE", "AFTER", "PUBLIC", "PRIVATE", "INTERFACE"})
_GENEX = re.compile(r"\$<(?:BUILD_INTERFACE|BUILD_LOCAL_INTERFACE):([^>]*)>")
_ROOT_VARS = re.compile(r"\$\{(?:CMAKE_SOURCE_DIR|PROJECT_SOURCE_DIR|\w+_SOURCE_DIR)\}/?")
_HERE_VARS = re.compile(r"\$\{(?:CMAKE_CURRENT_SOURCE_DIR|CMAKE_CURRENT_LIST_DIR)\}/?")
_MAKE_I = re.compile(r"(?<![\w-])-I[ \t]*(?P<d>[^\s'\"$()]+)")
_MESON = re.compile(r"\binclude_directories\s*\((?P<args>[^)]*)\)")


def _cmake_dirs(path: str, text: str) -> list[str]:
    here = dir_of(path)
    text = re.sub(r"#[^\n]*", "", text)
    out = []
    for m in _CMAKE_CALL.finditer(text):
        args = _GENEX.sub(r"\1", m.group("args"))
        toks = re.findall(r'"[^"]*"|\S+', args)
        if m.group(0).lower().startswith("target_"):
            toks = toks[1:]  # the target name
        for t in toks:
            t = t.strip('"')
            if t in _CMAKE_KW or t.startswith("$<"):
                continue
            if _ROOT_VARS.match(t):
                d = join_dir(".", _ROOT_VARS.sub("", t, count=1) or ".")
            else:
                d = join_dir(here, _HERE_VARS.sub("", t, count=1) or ".")
            if d is not None and "${" not in _HERE_VARS.sub("", _ROOT_VARS.sub("", t)):
                out.append(d)
    return out


def _cmake_groups(path: str, text: str, paths: frozenset[str]) -> list[set[str]]:
    """C and C++ files named in one CMake command: built into one target (`add_executable(t a.cc b.cc)`).

    A `${VAR}` that a `set(VAR ...)` in the same file gave is expanded; a command's
    first word names a file when that word plus a source suffix is one
    (`add_fmt_test(format-test)` -> format-test.cc), as a project's own add-a-test
    function builds it.
    """
    here = dir_of(path)
    text = re.sub(r"#[^\n]*", "", text)
    env: dict[str, list[str]] = {}
    for m in _CMAKE_SET.finditer(text):
        env[m.group("var")] = re.findall(r'"[^"]*"|[^\s"]+', m.group("vals"))
    out = []
    for m in _CMAKE_CMD.finditer(text):
        toks: list[str] = []
        for t in re.findall(r'"[^"]*"|[^\s"]+', m.group("args")):
            t = t.strip('"')
            v = _CMAKE_VAR.fullmatch(t)
            toks += env.get(v.group(1), []) if v else [t]
        group: set[str] = set()
        for n, t in enumerate(toks):
            if "${" in t or "$<" in t:
                continue
            t = _HERE_VARS.sub("", t)
            p = join_dir(here, t)
            if p is None:
                continue
            if p in paths and p.endswith(C_EXT):
                group.add(p)
            elif n == 0 and m.group("cmd").lower() != "set":
                group.update(q for e in C_SOURCE_EXT if (q := p + e) in paths)
        if len(group) > 1:
            out.append(group)
    return out


def _make_dirs(path: str, text: str) -> list[str]:
    here = dir_of(path)
    return [d for m in _MAKE_I.finditer(text) if (d := join_dir(here, m.group("d"))) is not None]


def _meson_dirs(path: str, text: str) -> list[str]:
    here = dir_of(path)
    out = []
    for m in _MESON.finditer(text):
        for q in re.findall(r"'([^']*)'", m.group("args")):
            d = join_dir(here, q)
            if d is not None:
                out.append(d)
    return out


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Include directories (build files first, then include/ and src/), and C files by stem and by name."""
    dirs_with_files: set[str] = set()
    for p in paths:
        d = dir_of(p)
        while d != "." and d not in dirs_with_files:
            dirs_with_files.add(d)
            d = dir_of(d)
    has_c = False
    stems: dict[str, list[str]] = {}
    names: dict[str, list[str]] = {}
    for p in sorted(paths):
        name = p.rsplit("/", 1)[-1]
        names.setdefault(name, []).append(p)
        if p.endswith(C_EXT):
            has_c = True
            stems.setdefault(PurePosixPath(name).stem, []).append(p)
    if not has_c:
        return {}
    found: list[str] = []
    groups: dict[str, set[str]] = {}
    for p in sorted(sources):
        name = p.rsplit("/", 1)[-1]
        if name == "CMakeLists.txt" or name.endswith(".cmake"):
            text = textio.decode_outside(sources[p])
            found += _cmake_dirs(p, text)
            for g in _cmake_groups(p, text, paths):
                tests = {q for q in g if matches_test(q.split("/"), TEST_PATTERNS)}
                for q in g:  # a library source never links to a test it is built with
                    groups.setdefault(q, set()).update(g - {q} if q in tests else g - {q} - tests)
        elif name in ("Makefile", "GNUmakefile", "makefile") or name.endswith(".mk"):
            found += _make_dirs(p, textio.decode_outside(sources[p]))
        elif name == "meson.build":
            found += _meson_dirs(p, textio.decode_outside(sources[p]))
    conventional = sorted((d for d in dirs_with_files if d.rsplit("/", 1)[-1] in ("include", "src")),
                          key=lambda d: (d.count("/"), d))
    out: list[str] = []
    for d in found + conventional:
        if (d == "." or d in dirs_with_files) and d not in out:
            out.append(d)
    support: dict[str, list[str]] = {}  # directory -> its C sources that are not tests
    for p in sorted(paths):
        if p.endswith(C_SOURCE_EXT) and not matches_test(p.split("/"), TEST_PATTERNS):
            support.setdefault(dir_of(p), []).append(p)
    return {"c_include_dirs": tuple(out),
            "c_targets": {k: tuple(sorted(v)) for k, v in sorted(groups.items())},
            "c_support": {k: tuple(v) for k, v in support.items()},
            "c_stems": {k: tuple(v) for k, v in stems.items()},
            "c_names": {k: tuple(v) for k, v in names.items() if any(x.endswith(C_EXT) for x in v)
                        or "." not in k or k.endswith((".def", ".inc", ".x", ".tbl", ".gen"))}}


def _resolve(path: str, quoted: bool, spec: str, f: RepoFacts) -> str | None:
    if quoted:
        p = join_dir(dir_of(path), spec)
        if p is not None and p in f.paths:
            return p
    for d in f.c_include_dirs:
        p = join_dir(d, spec)
        if p is not None and p in f.paths:
            return p
    if quoted:
        p = join_dir(".", spec)
        if p is not None and p in f.paths:
            return p
    if not quoted and "/" not in spec:
        return None  # <math.h>: a system header, never a same-named repo file
    name = spec.rsplit("/", 1)[-1]
    hits = [q for q in f.c_names.get(name, ()) if q == spec or q.endswith("/" + spec.lstrip("./"))]
    return hits[0] if len(hits) == 1 else None


def _nearest(path: str, cands: list[str]) -> list[str]:
    """The candidates in path's own directory, else those sharing the most leading directories."""
    if not cands:
        return []
    here = dir_of(path)
    same = [c for c in cands if dir_of(c) == here]
    if same:
        return same
    best = max(_common_dirs(here, dir_of(c)) for c in cands)
    return [c for c in cands if _common_dirs(here, dir_of(c)) == best]


def _c_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """System and library headers a C or C++ file includes with <...> that no file of the repo answers
    to: stdio.h, sys/socket.h, boost/asio (a header two or more directories deep keeps two)."""
    s = scan(text, "c")
    out: set[str] = set()
    for m in _INCLUDE.finditer(s.nc):
        spec = m.group("spec").strip()
        if m.group("q") == '"' or s.code[m.start() + m.group(0).index("#")] != "#":
            continue
        if _resolve(path, False, spec, f) is None:
            out.add("/".join(spec.split("/")[:2]))
    return out


def _c(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "c")
    hits: set[str] = set()
    for m in _INCLUDE.finditer(s.nc):
        h = m.start() + m.group(0).index("#")
        if s.code[h] != "#":
            continue  # inside a string
        got = _resolve(path, m.group("q") == '"', m.group("spec").strip(), f)
        if got is not None:
            hits.add(got)
    stem = PurePosixPath(path).stem
    same = [p for p in f.c_stems.get(stem, ()) if p != path]
    if path.endswith(C_HEADER_EXT):
        hits.update(_nearest(path, [p for p in same if p.endswith(C_SOURCE_EXT)]))
    else:
        hits.update(_nearest(path, [p for p in same if p.endswith(C_HEADER_EXT)]))
    hits.update(f.c_targets.get(path, ()))
    if matches_test(path.split("/"), TEST_PATTERNS):
        hits.update(f.c_support.get(dir_of(path), ()))
    hits.discard(path)
    return hits
