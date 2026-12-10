"""COPY and CALL edges of one COBOL file, and the repo facts they need (rules in rco.lang.cobol)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.cobol.extract import COBOL_EXT, _names, source
from rco.lang.facts import RepoFacts, _common_dirs

TEST_PATTERNS = ("dirci:test", "dirci:tests", "stemprefix:TEST", "stemsuffix:TEST", "stemprefix:test_",
                 "stemsuffix:_test", "stemsuffix:-test")
COPY_DIRS = frozenset(("cpy", "copy", "copybook", "copybooks", "copylib", "inc"))
_COPY_ORDER = (".cpy", ".copy", ".cbl", ".cob", ".cobol", "")
_WORD = r"[A-Za-z0-9][A-Za-z0-9_-]*"
_COPY = re.compile(rf"(?<![\w-])COPY\s+(?:(?P<q>[\"'])(?P<lit>[^\"'\n]+)(?P=q)|(?P<n>{_WORD}))"
                   rf"(?:\s+(?:OF|IN)\s+(?:[\"'](?P<lq>[^\"'\n]+)[\"']|(?P<lib>{_WORD})))?", re.I)
_CALL = re.compile(r"(?<![\w-])CALL\s+(?P<q>[\"'])(?P<n>[^\"'\n]+)(?P=q)", re.I)
_CICS = re.compile(r"(?<![\w-])EXEC\s+CICS\s+(?:LINK|XCTL)\b(?P<body>.*?)(?<![\w-])END-EXEC\b", re.I | re.S)
_PROGRAM = re.compile(r"(?<![\w-])PROGRAM\s*\(\s*(?P<q>[\"'])(?P<n>[^\"'\n]+)(?P=q)\s*\)", re.I)


def _ext(name: str) -> str:
    suf = PurePosixPath(name).suffix.lower()
    return suf if suf in _COPY_ORDER else ""


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """COBOL files and extensionless files by upper-case stem, and PROGRAM-ID names to their files."""
    if not any(p.endswith(COBOL_EXT) for p in paths):
        return {}
    books: dict[str, list[str]] = {}
    for p in sorted(paths):
        name = p.rsplit("/", 1)[-1]
        if p.endswith(COBOL_EXT) or "." not in name:
            stem = name[: -len(PurePosixPath(name).suffix)] if p.endswith(COBOL_EXT) else name
            books.setdefault(stem.upper(), []).append(p)
    programs: dict[str, list[str]] = {}
    for p in sorted(sources):
        if p.endswith(COBOL_EXT):
            _, s = source(textio.decode_outside(sources[p]))
            for _, n in _names(s):
                programs.setdefault(n.upper(), []).append(p)
    return {"cobol_books": {k: tuple(v) for k, v in books.items()},
            "cobol_programs": {k: tuple(v) for k, v in programs.items()}}


def _nearest(path: str, cands: list[str]) -> list[str]:
    here = dir_of(path)
    best = max(_common_dirs(here, dir_of(c)) for c in cands)
    return [c for c in cands if _common_dirs(here, dir_of(c)) == best]


def _by_ext(cands: list[str]) -> str:
    return min(cands, key=lambda c: (_COPY_ORDER.index(_ext(c)), c))


def resolve_copy(path: str, name: str, lib: str, f: RepoFacts) -> str | None:
    """The copybook `COPY name [OF lib]` reads: own directory, the copy directories, then a unique one."""
    want = PurePosixPath(name).name
    stem = want[: -len(PurePosixPath(want).suffix)] if _ext(want) else want
    cands = [c for c in f.cobol_books.get(stem.upper(), ()) if c != path]
    if _ext(want):
        cands = [c for c in cands if c.rsplit("/", 1)[-1].upper() == want.upper()]
    if not cands:
        return None
    by_dir: dict[str, list[str]] = {}
    for c in cands:
        by_dir.setdefault(dir_of(c), []).append(c)
    here = dir_of(path)
    if here in by_dir:
        return _by_ext(by_dir[here])
    if lib:
        named = [d for d in by_dir if d.rsplit("/", 1)[-1].upper() == lib.upper()]
        if named:
            return _by_ext(by_dir[_nearest(path, named)[0]] if len(named) > 1 else by_dir[named[0]])
    copies = [d for d in by_dir if d.rsplit("/", 1)[-1].lower() in COPY_DIRS]
    if copies:
        near = _nearest(path, copies)
        if len(near) == 1:
            return _by_ext(by_dir[near[0]])
    if len(by_dir) == 1:
        return _by_ext(next(iter(by_dir.values())))
    return None


def resolve_program(path: str, name: str, f: RepoFacts) -> list[str]:
    """The files whose PROGRAM-ID is name, else the program files of that stem."""
    got = [p for p in f.cobol_programs.get(name.upper(), ()) if p != path]
    if got:
        return got
    return [p for p in f.cobol_books.get(name.upper(), ()) if p != path and not p.endswith(
        tuple(e for e in COBOL_EXT if e.lower() in (".cpy", ".copy")))]


def _cobol(path: str, text: str, f: RepoFacts) -> set[str]:
    _, s = source(text)
    hits: set[str] = set()
    for m in _COPY.finditer(s.nc):
        if s.code[m.start()] != s.nc[m.start()]:
            continue  # inside a string
        got = resolve_copy(path, m.group("lit") or m.group("n"), m.group("lq") or m.group("lib") or "", f)
        if got is not None:
            hits.add(got)
    for m in _CALL.finditer(s.nc):
        if s.code[m.start()] == s.nc[m.start()]:
            hits.update(resolve_program(path, m.group("n").strip(), f))
    for m in _CICS.finditer(s.nc):
        if s.code[m.start()] != s.nc[m.start()]:
            continue
        for p in _PROGRAM.finditer(m.group("body")):
            hits.update(resolve_program(path, p.group("n").strip(), f))
    hits.discard(path)
    return hits


def calls(body: str) -> set[str]:
    """No call graph: a paragraph is not a brace body, so a body calls nothing (as CSS and Docker)."""
    return set()
