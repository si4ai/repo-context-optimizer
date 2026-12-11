"""Go's resolved module set when no go.sum is in the tree (rco.ci.env, card 1439).

`go list -m all` lists the build list. It fails when go.sum lacks an entry
for a required module's go.mod, which is the case with no go.sum on disk at
all (envcheck G3). Then `go test` still builds when no package of a required
module is imported, so the probe asks instead which modules the packages and
their tests use: `go list -deps -test` with each package's module. When that
fails too (a package of a module without a go.sum entry is imported), `go
test` cannot build either: not detected, the tests run.

A module replaced by a local directory outside the working tree (`replace x
=> ../x`) is code the tree does not key: its files are hashed by path, size
and modification time, as Python's editable siblings are.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[list[str]], "bytes | None"]

LIST_ALL = ["go", "list", "-m", "all"]
USED = ["go", "list", "-deps", "-test", "-f",
        "{{with .Module}}{{.Path}} {{.Version}}{{with .Replace}} => {{.Path}} {{.Version}}{{end}}{{end}}",
        "./..."]
_SKIP = frozenset((".git", "node_modules", "vendor", "testdata"))


def installed(top: Path, run: Run, paths: Sequence[str] = ()) -> bytes | None:
    """The build list, or the modules the packages and tests use; None when neither lists."""
    out = run(LIST_ALL)
    label = b"all\n"
    if out is None:
        used = run(USED)
        if used is None:
            return None
        out = b"\n".join(sorted(set(x for x in used.split(b"\0")[0].splitlines() if x.strip())))
        label = b"used\n"
    return label + out + local_replacements(top, out)


def local_replacements(top: Path, listed: bytes) -> bytes:
    """`dir PATH SHA` for each `=> ./x`, `=> ../x` or `=> /x` target outside the tree."""
    top_r = os.path.realpath(top)
    lines = []
    for line in textio.decode_outside(listed).splitlines():
        _, sep, target = line.partition(" => ")
        if not sep:
            continue
        target = target.split()[0] if target.split() else ""
        if not target.startswith((".", "/")) and not (len(target) > 1 and target[1] == ":"):
            continue  # a module path and version: the checksum database keys it
        d = os.path.realpath(os.path.join(top, target))
        if d == top_r or d.startswith(top_r + os.sep) or not os.path.isdir(d):
            continue  # inside the tree: the tree keys it
        lines.append(f"\ndir {d} {_tree_hash(d)}")
    return textio.encode_outside(''.join(sorted(set(lines))))


def _tree_hash(root: str) -> str:
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(x for x in dirnames if x not in _SKIP)
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(textio.encode_outside(f'{os.path.relpath(p, root)} {st.st_size} {st.st_mtime_ns}\n'))
    return h.hexdigest()
