"""Import edges of one Go file, and the repo facts they need (rules in rco.lang.go)."""
from __future__ import annotations

import functools
import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts
from rco.core.modules import dir_of

_GO_IMPORT_BLOCK = re.compile(r"\bimport\s*\((?P<body>[^)]*)\)", re.S)
_GO_IMPORT_ONE = re.compile(r"\bimport\s+(?:[\w.]+\s+)?\"(?P<path>[^\"]+)\"")
_GO_PATH = re.compile(r"\"([^\"]+)\"")


def _specs(text: str) -> list[str]:
    """The import paths of a Go file: the one pass the edge rule and the external-import rule both read."""
    s = scan(text, "go")
    specs: list[str] = []
    for m in _GO_IMPORT_BLOCK.finditer(s.code):
        specs += _GO_PATH.findall(s.nc[m.start("body"):m.end("body")])
    for m in _GO_IMPORT_ONE.finditer(s.code):
        specs.append(s.nc[m.start("path"):m.end("path")])
    return specs


def _go_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Import paths outside the repo's modules: the standard library as written (`net/http`), anything
    else as host/owner/repo (`github.com/gin-gonic/gin`)."""
    out: set[str] = set()
    for spec in _specs(text):
        if spec == "C" or any(spec == mod or spec.startswith(mod + "/") for mod, _ in f.go_modules):
            continue
        parts = spec.split("/")
        out.add(spec if "." not in parts[0] else "/".join(parts[:3]))
    return out


def _go(path: str, text: str, f: RepoFacts) -> set[str]:
    """In-repo Go files that `path` imports: every non-test .go file of each
    imported package directory (excluding self).

    Recall-biased for discovery and caller resolution: in Go, every non-test .go file
    in a package directory shares one compilation unit, so importing a package makes
    every exported symbol in every non-test file of that directory reachable.
    """
    pkg_files = _go_pkg_files(f.paths)
    hits: set[str] = set()
    for spec in _specs(text):
        for mod, d in f.go_modules:
            if spec == mod or spec.startswith(mod + "/"):
                rest = spec[len(mod):].lstrip("/")
                target = rest if d == "." else (f"{d}/{rest}" if rest else d)
                target = target or "."
                hits.update(pkg_files.get(target, ()))
                break
    hits.discard(path)
    return hits


@functools.lru_cache(maxsize=4)
def _go_pkg_files(paths: frozenset[str]) -> dict[str, tuple[str, ...]]:
    """Directory -> sorted non-test .go files in that package directory, built once per
    repo path set instead of walking every path for every import spec."""
    grouped: dict[str, list[str]] = {}
    for p in sorted(paths):
        if p.endswith(".go") and not p.endswith("_test.go"):
            grouped.setdefault(dir_of(p), []).append(p)
    return {d: tuple(files) for d, files in grouped.items()}


def _go_dir_depth(d: str) -> int:
    return 0 if d == "." else d.count("/") + 1


_GO_USE = re.compile(r"^\s*use\s+(?P<one>[^\s(][^\s]*)\s*$|^\s*use\s*\((?P<many>[^)]*)\)", re.M)
_GO_REPLACE = re.compile(r"^\s*replace\s+(?P<one>[^(\n][^\n]*)$|^\s*replace\s*\((?P<many>[^)]*)\)", re.M)
_LOCAL = ("./", "../")


def _strip(text: str) -> str:
    return re.sub(r"//[^\n]*", "", text)


def _unquote(word: str) -> str:
    return word.strip('"`')


def _go_dirs(p: str, text: str, paths: frozenset[str]) -> tuple[list[str], list[tuple[str, str]], list[tuple[str, str]]]:
    """from a go.work or go.mod: used dirs, local replaces, and module-to-module replaces."""
    here = dir_of(p)
    text = _strip(text)
    used: list[str] = []
    for m in _GO_USE.finditer(text):
        for word in (m.group("one") or m.group("many") or "").split():
            d = _local(here, _unquote(word), paths)
            if d is not None:
                used.append(d)
    replaced: list[tuple[str, str]] = []
    mod_replaced: list[tuple[str, str]] = []
    for m in _GO_REPLACE.finditer(text):
        for line in (m.group("one") or m.group("many") or "").splitlines():
            left, arrow, right = line.partition("=>")
            words, target = left.split(), right.split()
            if arrow and words and target:
                old_mod = _unquote(words[0])
                tgt = _unquote(target[0])
                d = _local(here, tgt, paths)
                if d is not None:
                    replaced.append((old_mod, d))
                elif not tgt.startswith(_LOCAL) and tgt != ".":
                    mod_replaced.append((old_mod, tgt))
    return used, replaced, mod_replaced


def _local(here: str, word: str, paths: frozenset[str]) -> str | None:
    """The repo directory a relative path names from here when it holds a go.mod, else None."""
    if not word.startswith(_LOCAL) and word != ".":
        return None
    d = posixpath.normpath(posixpath.join("" if here == "." else here, word))
    if d.startswith("..") or d.startswith("/"):
        return None
    d = d or "."
    return d if ("go.mod" if d == "." else d + "/go.mod") in paths else None


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """go.mod module paths with their directories.

    A directory a go.work uses, or a replace line sends a module path to, is the one that path
    means when two go.mod files in the tree declare it; a replace to a directory whose go.mod
    names another module still binds the replaced path to that directory."""
    declared: dict[str, str] = {}  # directory -> the module its go.mod declares
    workspace: set[str] = set()  # directories a go.work uses
    replaced: set[tuple[str, str]] = set()  # (module path, directory) a replace line names
    mod_replaced: list[tuple[str, str]] = []  # (old_mod, new_mod) module-to-module replace
    for p in sorted(paths):
        name = p.rsplit("/", 1)[-1]
        if name not in ("go.mod", "go.work") or p not in sources:
            continue
        text = textio.decode_outside(sources[p], strip_bom=True)
        used, sent, msent = _go_dirs(p, text, paths)
        replaced.update(sent)
        mod_replaced += msent
        if name == "go.work":
            workspace.update(used)
            continue
        m = re.search(r"^\s*module\s+(\S+)", text, re.M)
        if m:
            declared[dir_of(p)] = m.group(1).strip('"')
    by_mod: dict[str, list[str]] = {}
    for d, mod in declared.items():
        by_mod.setdefault(mod, []).append(d)
    for old_mod, new_mod in mod_replaced:
        for d in by_mod.get(new_mod, ()):
            replaced.add((old_mod, d))
    go = {(mod, d) for d, mod in declared.items()} | replaced
    preferred = replaced | {(declared[d], d) for d in workspace if d in declared}
    # longest module path first; the same path prefers a directory a replace or go.work names,
    # then the shallower tree (card 1350)
    ordered = sorted(go, key=lambda x: (-len(x[0]), x not in preferred, _go_dir_depth(x[1]), x[0], x[1]))
    return {"go_modules": tuple(ordered)}
