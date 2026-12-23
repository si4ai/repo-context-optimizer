"""The JVM class lookup Java and Kotlin share: either language's file can import the other's."""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.facts import RepoFacts, _common_dirs, _token_overlap
from rco.lang.literals import PLAIN, call_literals
from rco.lang.resolve_package import pick_nearest, source_root
from rco.core.modules import dir_of


_FOR_NAME = re.compile(r"\bClass\s*\.\s*forName\s*\(")
_CLASS_NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?:\$\w+)*")


def class_for_name(s: Scan, kotlin: bool) -> list[str]:
    """Dotted names `Class.forName("a.b.C")` spells out, a nested `a.b.C$D` as its outer class.

    Literal only: a name built by `+`, a variable, and in Kotlin a string with a `$` template add nothing.
    """
    names = call_literals(s, _FOR_NAME, forbid=PLAIN + (("$",) if kotlin else ()))
    return sorted({n.split("$", 1)[0] for n in names if _CLASS_NAME.fullmatch(n)})


def _kt_croot(c: str, f: RepoFacts) -> str:
    return source_root(dir_of(c), f.kt_pkg.get(c, ""))


def _kt_pick(hits: tuple[str, ...], root: str, here: str, f: RepoFacts) -> list[str]:
    """Twin declarations (common and jvm source sets, say): own root, nearest; ties all stay."""
    def key(c: str) -> tuple:
        cr = _kt_croot(c, f)
        return (cr != root, -_common_dirs(dir_of(c), here), -_token_overlap(cr, root))
    return pick_nearest(hits, key)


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
    def key(c: str) -> tuple:
        croot = c[:len(c) - tail].rstrip("/")
        # guava-tests/test sits nearer guava/src than android/ or the gwt super-source
        return (croot != root, -_common_dirs(dir_of(c), here), -_token_overlap(croot, root))
    return pick_nearest(hits, key)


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


_REVERSE_DOMAIN = frozenset({"com", "org", "io", "net", "dev", "app", "co", "edu", "gov", "ai", "me"})


def _jvm_prefixes(f: RepoFacts) -> frozenset[str]:
    """First two segments of every package the repo declares, as paths (com/acme)."""
    def build() -> frozenset[str]:
        pkgs = set(f.java_pkgs) | set(f.kt_pkg.values()) | set(f.kt_names)
        return frozenset("/".join(p.split("/")[:2]) for p in pkgs if p)
    return f.derived("jvm_prefixes", build)  # type: ignore[return-value]


def jvm_external(dotted: str, f: RepoFacts) -> str:
    """The package head a Java or Kotlin import names when the repo does not declare it, else "".

    The package is the lower-case segments before the first type name; the head is its first
    three segments under a reverse-domain root (io.jsonwebtoken, org.springframework.web)
    and its first two otherwise (java.util, kotlinx.coroutines).
    """
    pkg: list[str] = []
    for seg in dotted.split("."):
        if not seg[:1].islower():
            break
        pkg.append(seg)
    if not pkg or "/".join(pkg[:2]) in _jvm_prefixes(f):
        return ""
    return ".".join(pkg[: 3 if pkg[0] in _REVERSE_DOMAIN else 2])
