"""What a JavaScript run depends on besides the git tree (card 1422).

`runtime` is the `probe:js` component: Bun and Deno versions, read only for a
tree that has their files (a Bun or Deno lock or config), because `node
--version` says nothing about them. `installed` is the resolved set when no
lock is at the tree root: every package.json under a node_modules directory,
read from disk, so it works for npm, Yarn, pnpm and Bun layouts, and gives a
state (possibly the empty one) where `npm ls` exits 1 for a missing or
out-of-range dependency.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Sequence

Run = Callable[[list[str]], "bytes | None"]

# a tool's version is read when the tree has one of its files
TOOLS = {"bun": ("bun.lock", "bun.lockb", "bunfig.toml"),
         "deno": ("deno.json", "deno.jsonc", "deno.lock")}
_SKIP_DIRS = frozenset(("target", "__pycache__"))  # besides dot directories


def runtime(top: Path, run: Run) -> bytes:
    """`tool=version` for each of Bun and Deno that the tree uses; `absent` when it is not on PATH
    (the tests may run under node), nothing for a tree that does not use them."""
    lines = []
    for tool, files in TOOLS.items():
        if any((top / f).is_file() for f in files):
            out = run([tool, "--version"])
            lines.append(f"{tool}=" + ("absent" if out is None else out.decode("utf-8", "replace")))
    return "\n".join(lines).encode()


def installed(top: Path, run: Run, paths: Sequence[str] = ()) -> bytes:
    """One line per installed package, `PATH NAME VERSION`, over every node_modules
    in the tree (the root's and each workspace package's); the same bytes for a
    checkout anywhere. A package with no node_modules at all is the empty set, not an error."""
    top_s = str(top)
    lines: list[str] = []
    for nm in _node_modules(top):
        _packages(nm, top, top_s, lines)
    return "\n".join(sorted(lines)).encode("utf-8", "surrogateescape")


def _node_modules(top: Path) -> list[Path]:
    found = []
    for dirpath, dirnames, _ in os.walk(top):
        if "node_modules" in dirnames:
            found.append(Path(dirpath) / "node_modules")
        dirnames[:] = [d for d in dirnames
                       if d != "node_modules" and not d.startswith(".") and d not in _SKIP_DIRS]
    return found


def _packages(directory: Path, top: Path, top_s: str, out: list[str]) -> None:
    """Add a line per package under a node_modules (or scope, or pnpm store) directory."""
    try:
        entries = sorted(os.scandir(directory), key=lambda e: e.name)
    except OSError:
        return
    for e in entries:
        if e.name == ".bin" or e.name == ".cache":
            continue
        rel = os.path.relpath(e.path, top)
        if e.is_symlink():
            target = os.readlink(e.path).replace(top_s, "<top>")
            out.append(f"{rel} -> {target} {_identity(Path(e.path) / 'package.json')}")
        elif e.is_dir(follow_symlinks=False):
            manifest = Path(e.path) / "package.json"
            if manifest.is_file():
                out.append(f"{rel} {_identity(manifest)}")
                nested = Path(e.path) / "node_modules"  # a package's own dependencies
                if nested.is_dir():
                    _packages(nested, top, top_s, out)
            else:  # a scope (@org), pnpm's .pnpm store or one of its entries
                _packages(Path(e.path), top, top_s, out)


def _identity(manifest: Path) -> str:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8", errors="replace"))
        return f"{data.get('name', '')} {data.get('version', '')}"
    except (OSError, ValueError, AttributeError):
        return "unreadable"
