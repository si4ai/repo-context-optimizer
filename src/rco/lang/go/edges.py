"""Import edges of one Go file, and the repo facts they need (rules in rco.lang.go)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping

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
                go_files = sorted(p for p in f.paths if dir_of(p) == target and p.endswith(".go")
                                  and not p.endswith("_test.go"))
                if go_files:
                    hits.add(go_files[0])
                break
    return hits


def _go_dir_depth(d: str) -> int:
    return 0 if d == "." else d.count("/") + 1


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """go.mod module paths with their directories."""
    go: list[tuple[str, str]] = []
    for p in sorted(paths):
        if PurePosixPath(p).name != "go.mod" or p not in sources:
            continue
        m = re.search(r"^\s*module\s+(\S+)", sources[p].decode("utf-8-sig", "replace"), re.M)
        if m:
            go.append((m.group(1).strip('"'), dir_of(p)))
    # longest module path first; same path prefers the shallower tree (card 1350)
    go.sort(key=lambda x: (-len(x[0]), _go_dir_depth(x[1]), x[0], x[1]))
    return {"go_modules": tuple(go)}
