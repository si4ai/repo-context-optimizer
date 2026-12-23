"""Import edges of one Java file, and the repo facts they need (rules in rco.lang.java)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _common_dirs
from rco.lang.jvm import _java_class, _java_pick, _java_pkg_files, _kt_lookup, _kt_pick, class_for_name, jvm_external
from rco.lang.resolve_package import source_root
from rco.core.modules import dir_of

_JAVA_ID = r"[A-Za-z_$][\w$]*"
_JAVA_IMPORT = re.compile(rf"\bimport\s+(?:static\s+)?(?P<name>{_JAVA_ID}(?:\s*\.\s*{_JAVA_ID})*)"
                          r"(?P<star>\s*\.\s*\*)?\s*;")
_JAVA_PACKAGE = re.compile(rf"\bpackage\s+(?P<name>{_JAVA_ID}(?:\s*\.\s*{_JAVA_ID})*)\s*;")


def _java(path: str, text: str, f: RepoFacts) -> set[str]:
    if not f.java_stems:
        return set()
    s = scan(text, "java")
    here = dir_of(path)
    pm = _JAVA_PACKAGE.search(s.code)
    pdir = re.sub(r"\s+", "", pm.group("name")).replace(".", "/") if pm else ""
    root = source_root("" if here == "." else here, pdir)
    idents = set(re.findall(_JAVA_ID, s.code))
    hits: set[str] = set()
    imported: set[str] = set()
    for m in _JAVA_IMPORT.finditer(s.code):
        fq = re.sub(r"\s+", "", m.group("name"))
        if not m.group("star"):
            imported.add(fq.rsplit(".", 1)[-1])
        t = _java_class(fq, f, root, here) or (_kt_lookup(fq.split("."), f, root, here) if f.kt_names else [])
        if t and (not m.group("star") or fq.rsplit(".", 1)[-1][:1].isupper()):
            hits.update(t)
            continue
        if m.group("star"):  # a package: the classes of it this file names
            pkg = fq.replace(".", "/")
            by_dir: dict[str, list[str]] = {}
            for c in _java_pkg_files(f, pkg):
                if PurePosixPath(c).stem in idents:
                    by_dir.setdefault(dir_of(c), []).append(c)
            if by_dir:  # twin directories: the nearest ones; a tie keeps them all
                def dkey(x: str) -> tuple:
                    return (x != (root + "/" + pkg if root else pkg), -_common_dirs(x, here))
                best = min(dkey(x) for x in by_dir)
                for x in by_dir:
                    if dkey(x) == best:
                        hits.update(by_dir[x])
    for fq in class_for_name(s, kotlin=False):  # Class.forName("a.b.C"), spelled out
        parts = fq.split(".")
        hits.update(_java_class(fq, f, root, here) or (_kt_lookup(parts, f, root, here) if f.kt_names else []))
    if f.kt_names:  # Kotlin declarations of the same package or of a wildcard import
        for pk in [fq.replace(".", "/") for fq in (re.sub(r"\s+", "", m.group("name"))
                                                    for m in _JAVA_IMPORT.finditer(s.code) if m.group("star"))] + [pdir]:
            for nm, files in f.kt_names.get(pk, {}).items():
                if nm in idents and (pk != pdir or nm not in imported):
                    hits.update(_kt_pick(files, root, here, f))
    # same package: no import needed, and the package may sit under another source root
    # (src/test/java names a class of src/main/java). A file with no package line is in the
    # default package, shared by every other file with none.
    by_stem: dict[str, list[str]] = {}
    for c in _java_pkg_files(f, pdir, here):
        stem = PurePosixPath(c).stem
        if stem in idents and stem not in imported:
            by_stem.setdefault(stem, []).append(c)
    for stem, cands in by_stem.items():
        hits.update(_java_pick(cands, root, here, len(pdir + "/" + stem + ".java") if pdir else len(stem) + 5))
    return hits


def _java_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Package heads (jvm_external) a Java file imports that the repo does not declare."""
    code = scan(text, "java").code
    names = (jvm_external(re.sub(r"\s+", "", m.group("name")), f) for m in _JAVA_IMPORT.finditer(code))
    return {n for n in names if n}


def _java_package(text: str) -> str:
    """The package a Java file declares, as a path ("" for none)."""
    def compute() -> str:
        pm = _JAVA_PACKAGE.search(scan(text, "java").code)
        return re.sub(r"\s+", "", pm.group("name")).replace(".", "/") if pm else ""
    from rco.core import memo
    from rco.store.facts import cached_facts
    return memo.cached("java_pkg", text, lambda: cached_facts("java_pkg", text, compute))


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """.java paths by stem, by directory and by the package each one declares."""
    stems: dict[str, list[str]] = {}
    jdirs: dict[str, list[str]] = {}
    jpkg: dict[str, str] = {}
    jpkgs: dict[str, list[str]] = {}
    for p in sorted(paths):
        if p.endswith(".java"):
            stems.setdefault(PurePosixPath(p).stem, []).append(p)
            jdirs.setdefault(dir_of(p), []).append(p)
            if p in sources:
                jpkg[p] = _java_package(textio.decode_outside(sources[p], strip_bom=True))
                jpkgs.setdefault(jpkg[p], []).append(p)
    return {"java_stems": {k: tuple(v) for k, v in stems.items()},
            "java_dirs": {k: tuple(v) for k, v in jdirs.items()}, "java_pkg": jpkg,
            "java_pkgs": {k: tuple(v) for k, v in jpkgs.items()}}
