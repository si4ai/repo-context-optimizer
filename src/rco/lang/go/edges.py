"""Import edges of one Go file, and the repo facts they need (rules in rco.lang.go)."""
from __future__ import annotations

import functools
import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts
from rco.core.modules import dir_of

_GO_IMPORT_BLOCK = re.compile(r"\bimport\s*\((?P<body>[^)]*)\)", re.S)
_GO_IMPORT_ONE = re.compile(r"\bimport\s+(?:[\w.]+\s+)?\"(?P<path>[^\"]+)\"")
_GO_PATH = re.compile(r"\"([^\"]+)\"")


def _go(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "go")
    specs: list[str] = []
    for m in _GO_IMPORT_BLOCK.finditer(s.code):
        specs += _GO_PATH.findall(s.nc[m.start("body"):m.end("body")])
    for m in _GO_IMPORT_ONE.finditer(s.code):
        specs.append(s.nc[m.start("path"):m.end("path")])
    hits: set[str] = set()
    for spec in specs:
        for mod, d in f.go_modules:
            if spec == mod or spec.startswith(mod + "/"):
                rest = spec[len(mod):].lstrip("/")
                target = rest if d == "." else (f"{d}/{rest}" if rest else d)
                target = target or "."
                first = _first_go_file(f.paths).get(target)
                if first is not None:
                    hits.add(first)
                break
    return hits


@functools.lru_cache(maxsize=4)
def _first_go_file(paths: frozenset[str]) -> dict[str, str]:
    """Directory -> its first non-test .go file in path order, built once per repo
    path set instead of walking every path for every import spec."""
    first: dict[str, str] = {}
    for p in sorted(paths):
        if p.endswith(".go") and not p.endswith("_test.go"):
            first.setdefault(dir_of(p), p)
    return first


def _go_dir_depth(d: str) -> int:
    return 0 if d == "." else d.count("/") + 1


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """go.mod module paths with their directories."""
    go: list[tuple[str, str]] = []
    for p in sorted(paths):
        if PurePosixPath(p).name != "go.mod" or p not in sources:
            continue
        m = re.search(r"^\s*module\s+(\S+)", textio.decode_outside(sources[p], strip_bom=True), re.M)
        if m:
            go.append((m.group(1).strip('"'), dir_of(p)))
    # longest module path first; same path prefers the shallower tree (card 1350)
    go.sort(key=lambda x: (-len(x[0]), _go_dir_depth(x[1]), x[0], x[1]))
    return {"go_modules": tuple(go)}
