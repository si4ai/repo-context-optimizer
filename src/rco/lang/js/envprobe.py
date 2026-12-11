"""What a JavaScript run depends on besides the git tree (card 1422).

`runtime` is the `probe:js` component: `node --version`, and the Bun and Deno
versions, read only for a tree that has their files (a Bun or Deno lock or
config), because `node --version` says nothing about them; a Bun-only or
Deno-only runner (no node on PATH) stays detected. `installed` is the resolved set when no
lock is at the tree root: every package.json under a node_modules directory,
read from disk, so it works for npm, Yarn, pnpm and Bun layouts, and gives a
state (possibly the empty one) where `npm ls` exits 1 for a missing or
out-of-range dependency. Yarn Plug'n'Play's `.pnp.cjs` (which has no
node_modules) is hashed by content, and a package linked from outside the
tree (`npm link`, `pnpm link`) has its files read by path, size and
modification time, so a code change at the same version is seen (card 1440).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[list[str]], "bytes | None"]

# a tool's version is read when the tree has one of its files
TOOLS = {"bun": ("bun.lock", "bun.lockb", "bunfig.toml"),
         "deno": ("deno.json", "deno.jsonc", "deno.lock")}
_SKIP_DIRS = frozenset(("target", "__pycache__"))  # besides dot directories
# Yarn Plug'n'Play's map of every package to its version and place (card 1440)
PNP_FILES = (".pnp.cjs", ".pnp.js", ".pnp.data.json")
_LINK_SKIP = frozenset(("node_modules", ".git"))


def runtime(top: Path, run: Run) -> bytes | None:
    """`node=version`, and `tool=version` for each of Bun and Deno that the tree
    uses (`absent` when it is not on PATH: the tests may run under node).

    With no node on PATH the tests run under Bun or Deno or not at all: a
    tree that uses one of them that is on PATH reads `node=absent` and stays
    detected (card 1440); otherwise the runtime is not detected (None)."""
    node = run(["node", "--version"])
    lines = ["node=" + ("absent" if node is None else textio.decode_outside(node))]
    present = False
    for tool, files in TOOLS.items():
        if any((top / f).is_file() for f in files):
            out = run([tool, "--version"])
            present = present or out is not None
            lines.append(f"{tool}=" + ("absent" if out is None else textio.decode_outside(out)))
    if node is None and not present:
        return None
    return textio.key_bytes("\n".join(lines))


def installed(top: Path, run: Run, paths: Sequence[str] = ()) -> bytes:
    """One line per installed package, `PATH NAME VERSION`, over every node_modules
    in the tree (the root's and each workspace package's); the same bytes for a
    checkout anywhere. A package with no node_modules at all is the empty set, not an error."""
    top_s = str(top)
    lines: list[str] = []
    for nm in _node_modules(top):
        _packages(nm, top, top_s, lines)
    for name in PNP_FILES:  # Yarn Plug'n'Play: no node_modules; its map names every package
        try:
            data = (top / name).read_bytes()
        except OSError:
            continue
        for path in sorted({top_s, os.path.realpath(top)}, key=len, reverse=True):
            data = data.replace(os.fsencode(path), b"<top>")
        lines.append(f"{name} {hashlib.sha256(data).hexdigest()}")
    return textio.encode_outside('\n'.join(sorted(set(lines))))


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
            real = os.path.realpath(e.path)
            if not _inside(real, top) and os.path.isdir(real):
                out.append(f"linked {real} {_tree_hash(real)}")  # npm link, pnpm link: code outside the tree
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
        data = json.loads(textio.decode_outside(textio.read_outside(manifest)))
        return f"{data.get('name', '')} {data.get('version', '')}"
    except (OSError, ValueError, AttributeError):
        return "unreadable"


def _inside(path: str, top: Path) -> bool:
    t = os.path.realpath(top)
    return path == t or path.startswith(t + os.sep)


def _tree_hash(root: str) -> str:
    """A linked package's files by path, size and modification time (its own node_modules aside)."""
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _LINK_SKIP)
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(textio.encode_outside(f'{os.path.relpath(p, root)} {st.st_size} {st.st_mtime_ns}\n'))
    return h.hexdigest()
