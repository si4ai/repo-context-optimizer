"""Import edges of one Swift file, and the repo facts they need (spec in rco.registry)."""
from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import match_paren, scan
from rco.lang.literals import call_literals
from rco.lang.facts import RepoFacts, _common_dirs
from rco.core.modules import dir_of

_TARGET = re.compile(r"\.(?P<kw>target|testTarget|executableTarget|macro|plugin|systemLibrary)\s*\(")
_ARG = r"\b{}\s*:\s*\"(?P<v>[^\"]*)\""
_DEFAULT_ROOT = {"testTarget": "Tests", "plugin": "Plugins"}  # every other kind: Sources
_IMPORT = re.compile(r"^[ \t]*(?P<testable>@testable[ \t]+)?(?:@[A-Za-z_]\w*(?:\([^)\n]*\))?[ \t]+)*"
                     r"(?:(?:public|package|internal|fileprivate|private)[ \t]+)?"  # SE-0409 access
                     r"import[ \t]+(?:(?:typealias|struct|class|enum|protocol|let|var|func|actor)"
                     r"[ \t]+)?(?P<name>[A-Za-z_]\w*)", re.M)
_DECL = re.compile(r"(?P<mods>(?:(?:@[A-Za-z_][\w.]*(?:\([^()\n]*\))?|[a-z]+(?:\(set\))?)[ \t]+)*)"
                   r"(?:class|struct|enum|protocol|actor|typealias|func|var|let|macro)[ \t]+"
                   r"(?P<name>[A-Za-z_]\w*)")
_IDENT = re.compile(r"[A-Za-z_]\w*")
_PUBLIC = re.compile(r"(?<![\w(])(?:open|public|package)(?![\w(])")
_HIDDEN = re.compile(r"(?<![\w(])(?:private|fileprivate)(?![\w(])")
_INTERP = re.compile(r"\\\(")  # `\(` opens a string interpolation
_KIND_IMPORT = re.compile(r"(?<![\w(])import(?![\w(])")  # `import struct M.Name` declares nothing
_NS_CLASS = re.compile(r"\bNSClassFromString\s*\(")


def _manifest(path: str) -> bool:
    name = PurePosixPath(path).name
    return name == "Package.swift" or (name.startswith("Package@swift-") and name.endswith(".swift"))


def _targets(path: str, text: str) -> list[tuple[str, str]]:
    """(target name, source directory) of each target a Package.swift declares, as text."""
    s = scan(text, "swift")
    base = dir_of(path)
    out: list[tuple[str, str]] = []
    inside = -1  # `.target(name:)` inside a target's dependencies names a dependency, not a target
    for m in _TARGET.finditer(s.code):
        o = m.end() - 1
        if o < inside:
            continue
        inside = match_paren(s.code, o)
        args = s.nc[o:inside + 1]
        nm = re.search(_ARG.format("name"), args)
        if not nm:
            continue
        pm = re.search(_ARG.format("path"), args)
        rel = pm.group("v") if pm else f"{_DEFAULT_ROOT.get(m.group('kw'), 'Sources')}/{nm.group('v')}"
        d = posixpath.normpath(posixpath.join("" if base == "." else base, rel)) if rel else base
        if not d.startswith(".."):
            out.append((nm.group("v"), d))
    return out


def _under(p: str, d: str) -> bool:
    return d == "." or p == d or p.startswith(d + "/")


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Swift modules: each Package.swift target's directory (default Sources/<Target>), else
    the top-level folder (an Xcode project, best effort); and the top-level names each
    module's files declare."""
    swift = sorted(p for p in paths if p.endswith(".swift") and not _manifest(p))
    if not swift:
        return {}
    dirs: list[tuple[str, str]] = []  # (directory, target name)
    for p in sorted(paths):
        if PurePosixPath(p).name == "Package.swift" and p in sources:
            dirs += [(d, n) for n, d in _targets(p, textio.decode_outside(sources[p], strip_bom=True))]
    dirs.sort(key=lambda x: (-len(x[0]), x))
    module: dict[str, str] = {}
    targets: dict[str, list[str]] = {}
    for n_dir, n in dirs:
        targets.setdefault(n, []).append(n_dir)
    for p in swift:
        d = next((d for d, _n in dirs if _under(p, d)), None)
        if d is None:  # no target holds it: its top-level folder is its module
            d = p.split("/", 1)[0] if "/" in p else "."
            if d != "." and d not in targets.get(d, []):
                targets.setdefault(d, []).append(d)
        module[p] = d
    names: dict[str, dict[str, list[str]]] = {}
    public: dict[str, dict[str, list[str]]] = {}
    for p in swift:
        if p not in sources:
            continue
        s = scan(textio.decode_outside(sources[p], strip_bom=True), "swift")
        for m in _DECL.finditer(s.code):
            ls = s.code.rfind("\n", 0, m.start()) + 1
            if s.depth_at(m.start()) != 0 or s.code[ls:m.start()].strip():
                continue
            mods = m.group("mods")
            if _HIDDEN.search(mods) or _KIND_IMPORT.search(mods):
                continue
            names.setdefault(module[p], {}).setdefault(m.group("name"), []).append(p)
            if _PUBLIC.search(mods):
                public.setdefault(module[p], {}).setdefault(m.group("name"), []).append(p)

    def freeze(t: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, tuple[str, ...]]]:
        return {k: {n: tuple(sorted(set(v))) for n, v in sorted(t[k].items())} for k in sorted(t)}
    return {"swift_module": module,
            "swift_targets": {k: tuple(sorted(set(v))) for k, v in sorted(targets.items())},
            "swift_names": freeze(names), "swift_public": freeze(public)}


def _interpolated(nc: str) -> set[str]:
    """Names used inside string interpolations, `"tax=\\(Tax.of(x))"`: the scan blanks
    string text, and the code in `\\( )` runs (card 1425: the Swift fixture missed a
    module that calls another only from an interpolation)."""
    out: set[str] = set()
    for m in _INTERP.finditer(nc):
        depth, j = 1, m.end()
        while j < len(nc) and depth:
            depth += {"(": 1, ")": -1}.get(nc[j], 0)
            j += 1
        out |= set(_IDENT.findall(nc[m.end():j - 1]))
    return out


def _swift_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Modules a Swift file imports that are no target of the repo's packages."""
    s = scan(text, "swift")
    return {m.group("name") for m in _IMPORT.finditer(s.code) if m.group("name") not in f.swift_targets}


def _swift(path: str, text: str, f: RepoFacts) -> set[str]:
    own = f.swift_module.get(path)
    if own is None:
        return set()
    s = scan(text, "swift")
    idents = set(_IDENT.findall(s.code)) | _interpolated(s.nc)
    hits: set[str] = set()

    def named(table: Mapping[str, tuple[str, ...]]) -> None:
        for nm in idents & table.keys():
            hits.update(table[nm])
    named(f.swift_names.get(own, {}))  # same module: no import, the names it uses
    here = dir_of(path)
    for m in _IMPORT.finditer(s.code):
        dirs = [d for d in f.swift_targets.get(m.group("name"), ()) if d != own]
        if not dirs:
            continue
        best = max(_common_dirs(d, here) for d in dirs)
        for d in dirs:
            if _common_dirs(d, here) == best:
                # `@testable import` also sees internal names
                named((f.swift_names if m.group("testable") else f.swift_public).get(d, {}))
    # recall-biased string-literal edge: NSClassFromString("Module.Type") or NSClassFromString("Type")
    if "NSClassFromString" in text:
        for lit in call_literals(s, _NS_CLASS):
            if "." in lit:
                mod, _, cls = lit.partition(".")
                for d in f.swift_targets.get(mod, ()):
                    hits.update(f.swift_names.get(d, {}).get(cls, ()))
            else:
                for d_names in f.swift_names.values():
                    hits.update(d_names.get(lit, ()))
    return hits
