"""The JVM class lookup Java and Kotlin share: either language's file can import the other's."""
from __future__ import annotations

from rco.lang.facts import RepoFacts, _common_dirs, _token_overlap
from rco.core.modules import dir_of


def _kt_croot(c: str, f: RepoFacts) -> str:
    pk, d = f.kt_pkg.get(c, ""), dir_of(c)
    if d == pk:
        return ""
    return d[:len(d) - len(pk) - 1] if pk and d.endswith("/" + pk) else d


def _kt_pick(hits: tuple[str, ...], root: str, here: str, f: RepoFacts) -> list[str]:
    """Twin declarations (common and jvm source sets, say): own root, nearest; ties all stay."""
    if len(hits) == 1:
        return list(hits)

    def key(c: str) -> tuple:
        cr = _kt_croot(c, f)
        return (cr != root, -_common_dirs(dir_of(c), here), -_token_overlap(cr, root))
    best = min(key(c) for c in hits)
    return sorted(c for c in hits if key(c) == best)


def _kt_lookup(parts: list[str], f: RepoFacts, root: str, here: str) -> list[str]:
    """Kotlin files a dotted name points at: a.b.C, a.b.C.Inner, a.b.topLevelFun."""
    for i in range(len(parts), 0, -1):
        got = f.kt_names.get("/".join(parts[:i - 1]), {}).get(parts[i - 1])
        if got:
            return _kt_pick(got, root, here, f)
    return []


def _java_pick(hits: list[str], root: str, here: str, tail: int) -> list[str]:
    """Several files match one name (android/ and guava/, say): own root, then nearest.
    Files that tie on every rule all stay, so path order never decides."""
    if len(hits) == 1:
        return hits

    def key(c: str) -> tuple:
        croot = c[:len(c) - tail].rstrip("/")
        # guava-tests/test sits nearer guava/src than android/ or the gwt super-source
        return (croot != root, -_common_dirs(dir_of(c), here), -_token_overlap(croot, root))
    best = min(key(c) for c in hits)
    return sorted(c for c in hits if key(c) == best)


def _java_pkg_files(f: RepoFacts, pkg: str, here: str | None = None) -> list[str]:
    """Files of one package (a/b for a.b). A file is in it when its own package line says so;
    a directory that only ends with the package path (a/b/util for `package util;`) does not
    count. A file whose package line is unknown (no source read) counts by directory, and the
    importer's own directory (here) counts for a file of the same package or of unknown one."""
    out = list(f.java_pkgs.get(pkg, ()))
    if pkg:
        out += [c for d in f.java_dirs if d == pkg or d.endswith("/" + pkg)
                for c in f.java_dirs[d] if c not in f.java_pkg]
    if here is not None:
        out += [c for c in f.java_dirs.get(here, ()) if f.java_pkg.get(c, pkg) == pkg]
    return sorted(set(out))


def _java_class(fq: str, f: RepoFacts, root: str, here: str) -> list[str]:
    """File of the class a dotted name points at: a.b.C, or a.b.C.member, or a.b.C.D."""
    parts = fq.split(".")
    for i in range(len(parts), 0, -1):
        suffix = "/".join(parts[:i]) + ".java"
        hits = [c for c in f.java_stems.get(parts[i - 1], ()) if c == suffix or c.endswith("/" + suffix)]
        if hits:
            return _java_pick(hits, root, here, len(suffix))
    return []
