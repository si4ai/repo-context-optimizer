"""Import edges of one Kotlin file, and the repo facts they need (rules in rco.lang.kotlin)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts
from rco.lang.jvm import _java_class, _java_pkg_files, _kt_lookup, _kt_pick, class_for_name, jvm_external
from rco.lang.resolve_package import source_root
from rco.core.modules import dir_of

_KT_ID = r"[A-Za-z_]\w*"
_KT_MODS = ("public|private|protected|internal|open|abstract|final|sealed|data|enum|annotation|inner|"
            "value|inline|companion|const|lateinit|override|operator|infix|suspend|tailrec|external|"
            "expect|actual")
_KT_TOP = re.compile(
    rf"^[ \t]*(?:(?:{_KT_MODS}|@\w+(?::\w+)?(?:\([^)\n]*\))?)[ \t]+)*"
    rf"(?:(?:class|interface|object|typealias)[ \t]+(?P<n>{_KT_ID})|fun[ \t]+interface[ \t]+(?P<n2>{_KT_ID})"
    rf"|(?:fun|val|var)[ \t]+(?:<[^>\n]*>[ \t]*)?(?:[\w<>?,. ]*\.)?(?P<f>{_KT_ID}))", re.M)
_KT_JVMNAME = re.compile(r'@file:JvmName\(\s*(?:name\s*=\s*)?"([A-Za-z_]\w*)"\s*\)')
_KT_PACKAGE = re.compile(rf"^[ \t]*package[ \t]+(?P<name>{_KT_ID}(?:[ \t]*\.[ \t]*{_KT_ID})*)", re.M)
_KT_IMPORT = re.compile(rf"^[ \t]*import[ \t]+(?P<name>{_KT_ID}(?:[ \t]*\.[ \t]*{_KT_ID})*)(?P<star>[ \t]*\.[ \t]*\*)?"
                        rf"(?:[ \t]+as[ \t]+(?P<alias>{_KT_ID}))?", re.M)


def _kt_file_facts(text: str) -> tuple[str, tuple[str, ...], tuple[tuple[str, bool, str], ...]]:
    """(package as a path, top-level names, imports (dotted name, star, alias)) of a Kotlin file."""
    def compute():
        s = scan(text, "kotlin")
        code = s.code
        pm = _KT_PACKAGE.search(code)
        pk = re.sub(r"\s+", "", pm.group("name")).replace(".", "/") if pm else ""
        tops = [m for m in _KT_TOP.finditer(code)
                if s.depth_at(m.start("n") if m.group("n") else m.start()) == 0]
        names = {m.group("n") or m.group("n2") or m.group("f") for m in tops}
        if any(m.group("f") for m in tops):  # Java sees top-level functions through the file facade
            jn = _KT_JVMNAME.search(s.nc)
            names.add("@facade:" + (jn.group(1) if jn else ""))
        imps = tuple((re.sub(r"\s+", "", m.group("name")), bool(m.group("star")), m.group("alias") or "")
                     for m in _KT_IMPORT.finditer(code))
        return pk, tuple(sorted(n for n in names if n)), imps
    from rco.core import memo
    from rco.store.facts import cached_facts
    return memo.cached("kt_facts", text, lambda: cached_facts("kt_facts", text, compute))


def _kt_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Package heads (jvm_external) a Kotlin file imports that the repo does not declare; the
    imports are the ones _kt_file_facts already read for the edges."""
    names = (jvm_external(name, f) for name, _star, _alias in _kt_file_facts(text)[2])
    return {n for n in names if n}


def _kt(path: str, text: str, f: RepoFacts) -> set[str]:
    if not f.kt_pkg and not f.java_stems:
        return set()
    s = scan(text, "kotlin")
    here = dir_of(path)
    pk, _names, imports = _kt_file_facts(text)
    root = source_root(here, pk)
    idents = set(re.findall(_KT_ID, s.code))
    hits: set[str] = set()
    imported: set[str] = set()
    for name, star, alias in imports:
        parts = name.split(".")
        if not star:
            imported.add(alias or parts[-1])
        got = _kt_lookup(parts, f, root, here)
        if not got and not star:
            got = _java_class(name, f, root, here)
        if got:
            hits.update(got)
            if not star:
                continue
        if star:  # a package: the declarations of it this file names
            pkg = "/".join(parts)
            for nm, files in f.kt_names.get(pkg, {}).items():
                if nm in idents:
                    hits.update(_kt_pick(files, root, here, f))
            for c in _java_pkg_files(f, pkg):
                if PurePosixPath(c).stem in idents:
                    hits.add(c)
    for fq in class_for_name(s, kotlin=True):  # Class.forName("a.b.C"), spelled out
        parts = fq.split(".")
        hits.update(_kt_lookup(parts, f, root, here) or _java_class(fq, f, root, here))
    # same package: no import needed, in any source root that holds it
    for nm, files in f.kt_names.get(pk, {}).items():
        if nm in idents and nm not in imported:
            hits.update(_kt_pick(files, root, here, f))
    for c in _java_pkg_files(f, pk, None):
        stem = PurePosixPath(c).stem
        if stem in idents and stem not in imported:
            hits.add(c)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """.kt package of each file, and package -> declared name -> files."""
    kt_pkg: dict[str, str] = {}
    kt_names: dict[str, dict[str, list[str]]] = {}
    for p in sorted(paths):
        if p.endswith(".kt") and p in sources:
            pk, names, _imports = _kt_file_facts(textio.decode_outside(sources[p], strip_bom=True))
            kt_pkg[p] = pk
            for nm in names:
                if nm.startswith("@facade:"):  # the JVM class of the file's top-level functions
                    nm = nm[8:] or PurePosixPath(p).stem + "Kt"
                kt_names.setdefault(pk, {}).setdefault(nm, []).append(p)
    return {"kt_pkg": kt_pkg,
            "kt_names": {pk: {nm: tuple(v) for nm, v in d.items()} for pk, d in kt_names.items()}}
