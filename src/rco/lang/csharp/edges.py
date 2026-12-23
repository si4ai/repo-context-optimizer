"""Import edges of one C# file, and the repo facts they need (rules in rco.lang.csharp)."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _common_dirs, _norm
from rco.lang.literals import call_literals
from rco.lang.resolve_package import pick_nearest
from rco.core.modules import dir_of

_CS_ID = r"[A-Za-z_]\w*"
_CS_NS = re.compile(rf"\bnamespace\s+(?P<name>{_CS_ID}(?:\s*\.\s*{_CS_ID})*)\s*[{{;]")
_CS_TYPE = re.compile(rf"\b(?:class|struct|interface|enum|record(?:\s+(?:class|struct))?)\s+"
                      rf"(?P<name>{_CS_ID})\s*(?=[<:{{(;]|where\b|$)", re.M)
_CS_DELEGATE = re.compile(rf"\bdelegate\b[^;(){{}}]*?\b(?P<name>{_CS_ID})\s*(?:<[^>;(){{}}]*>)?\s*\(")
_CS_USING = re.compile(rf"\b(?P<g>global\s+)?using\s+(?:(?P<static>static\s+)|(?P<alias>{_CS_ID})\s*=\s*)?"
                       rf"(?P<name>{_CS_ID}(?:\s*\.\s*{_CS_ID})*)\s*;")
_CS_GET_TYPE = re.compile(r"\bType\s*\.\s*GetType\s*\(")
_CS_ASM_LOAD = re.compile(r"\bAssembly\s*\.\s*Load\s*\(")
_CS_TYPE_NAME = re.compile(rf"{_CS_ID}(?:\.{_CS_ID})*(?:`\d+)?(?:\+{_CS_ID}(?:`\d+)?)*")
_CS_ASM_NAME = re.compile(r"<AssemblyName>\s*(?P<n>[^<\s]+)\s*</AssemblyName>")
_CS_REF = re.compile(r"<ProjectReference\s[^>]*?Include\s*=\s*\"(?P<p>[^\"]+)\"", re.I)


def _cs_file_facts(text: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[tuple, ...]]:
    """(namespaces, type names, usings) a C# file declares; usings are (global, kind, alias, name)."""
    def compute():
        code = scan(text, "csharp").code
        nss = tuple(dict.fromkeys(re.sub(r"\s+", "", m.group("name")) for m in _CS_NS.finditer(code)))
        types = {m.group("name") for m in _CS_TYPE.finditer(code)} - {"where", "new", "class", "struct"}
        types |= {m.group("name") for m in _CS_DELEGATE.finditer(code)}
        uses = tuple((bool(m.group("g")), "static" if m.group("static") else ("alias" if m.group("alias") else "ns"),
                      m.group("alias") or "", re.sub(r"\s+", "", m.group("name")))
                     for m in _CS_USING.finditer(code))
        return nss, tuple(sorted(types)), uses
    from rco.core import memo
    from rco.store.facts import cached_facts
    return memo.cached("cs_facts", text, lambda: cached_facts("cs_facts", text, compute))


def _cs_index(paths: frozenset[str], sources: Mapping[str, bytes]):
    types: dict[str, dict[str, list[str]]] = {}
    glob: list[str] = []
    for p in sorted(paths):
        if not p.endswith(".cs") or p not in sources:
            continue
        nss, tnames, uses = _cs_file_facts(textio.decode_outside(sources[p], strip_bom=True))
        for ns in nss or ("",):
            bucket = types.setdefault(ns, {})
            for t in tnames:
                bucket.setdefault(t, []).append(p)
        glob += [n for g, k, _a, n in uses if g and k == "ns"]
    return ({ns: {t: tuple(v) for t, v in b.items()} for ns, b in types.items()},
            tuple(sorted(set(glob))))


def _cs_projects(csproj: Mapping[str, str]):
    dirs = sorted({dir_of(p) for p in csproj}, key=lambda x: (-len(x), x))
    refs: dict[str, set[str]] = {d: set() for d in dirs}
    for p, text in csproj.items():
        for m in _CS_REF.finditer(text):
            tgt = _norm(posixpath.join("" if dir_of(p) == "." else dir_of(p), m.group("p").replace("\\", "/")))
            if tgt:
                refs[dir_of(p)].add(dir_of(tgt))
    seen: dict[str, frozenset[str]] = {}
    for d in dirs:  # transitive closure, the project itself included
        todo, got = [d], {d}
        while todo:
            for n in refs.get(todo.pop(), ()):
                if n not in got:
                    got.add(n)
                    todo.append(n)
        seen[d] = frozenset(got)
    return tuple(dirs), seen


def _cs_project_of(path: str, f: RepoFacts) -> str | None:
    return next((d for d in f.cs_projects if d == "." or path.startswith(d + "/")), None)


def _reflected(s) -> tuple[list[tuple[str, str]], list[str]]:
    """(namespace, type) pairs `Type.GetType("N.T[, Assembly]")` spells out, and the names
    `Assembly.Load("Name[, ...]")` spells out. Literal only; a nested `T+U` is T."""
    types: list[tuple[str, str]] = []
    for lit in call_literals(s, _CS_GET_TYPE):
        name = lit.split(",", 1)[0].strip()
        if _CS_TYPE_NAME.fullmatch(name):
            ns, _, t = name.split("+", 1)[0].split("`", 1)[0].rpartition(".")
            types.append((ns, t))
    asms = [lit.split(",", 1)[0].strip() for lit in call_literals(s, _CS_ASM_LOAD)]
    return types, [a for a in asms if a]


_CS_FRAMEWORK = frozenset({"System", "Microsoft"})


def _cs_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Namespace heads a C# file's usings name that the repo declares no namespace under: the first
    three segments under System or Microsoft (System.Net.Http), the first two otherwise. The usings
    are the ones _cs_file_facts already read for the edges."""
    declared = f.derived("cs_namespaces", lambda: frozenset(f.cs_types))
    out: set[str] = set()
    for _g, _kind, _alias, name in _cs_file_facts(text)[2]:
        parts = name.split(".")
        if any(".".join(parts[:i]) in declared for i in range(len(parts), 0, -1)):
            continue
        out.add(".".join(parts[: 3 if parts[0] in _CS_FRAMEWORK else 2]))
    return out


def _cs(path: str, text: str, f: RepoFacts) -> set[str]:
    if not f.cs_types:
        return set()
    nss, _types, uses = _cs_file_facts(text)
    idents = set(re.findall(_CS_ID, scan(text, "csharp").code))
    me = _cs_project_of(path, f)
    sees = f.cs_visible.get(me) if me is not None else None
    visible: dict[str, None] = {}
    for ns in nss or ("",):  # the file's own namespace and its parents need no using
        parts = ns.split(".") if ns else []
        for i in range(len(parts), -1, -1):
            visible[".".join(parts[:i])] = None
    for ns in f.cs_global:
        visible[ns] = None
    named: list[tuple[str, str]] = []  # (namespace, type) a using names directly
    for _g, kind, _alias, name in uses:
        if kind == "ns":
            visible[name] = None
        else:  # using static N.T; using A = N.T;
            ns, _, t = name.rpartition(".")
            named.append((ns, t))
            visible[name] = None
    hits: set[str] = set()

    def take(files: tuple[str, ...], reflected: bool = False) -> None:
        keep = [c for c in files if c != path and (reflected or sees is None or _cs_project_of(c, f) is None
                                                    or _cs_project_of(c, f) in sees)]
        if not keep:
            return
        def pkey(c: str) -> tuple:  # own project, then nearest; projects that tie all stay
            pr = _cs_project_of(c, f) or ""
            return (pr != (me or ""), -_common_dirs(pr, dir_of(path)))
        hits.update(pick_nearest(keep, pkey))

    for ns in visible:
        bucket = f.cs_types.get(ns)
        if not bucket:
            continue
        for t in idents.intersection(bucket) if len(idents) < len(bucket) else (x for x in bucket if x in idents):
            take(bucket[t])
    for ns, t in named:
        files = f.cs_types.get(ns, {}).get(t)
        if files:
            take(files)
    s_code = scan(text, "csharp")
    if "GetType" in text or "Load" in text:  # reflection by a spelled-out name needs no using or project reference
        types, asms = _reflected(s_code)
        for ns, t in types:
            files = f.cs_types.get(ns, {}).get(t)
            if files:
                take(files, reflected=True)
        for a in asms:
            hits.update(c for c in f.cs_assemblies.get(a, ()) if c != path)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Types per namespace, global usings, and .csproj visibility."""
    csproj: dict[str, str] = {}
    assemblies: dict[str, list[str]] = {}
    for p in sorted(paths):
        if p.rsplit("/", 1)[-1].endswith(".csproj") and p in sources:
            csproj[p] = textio.decode_outside(sources[p], strip_bom=True)
            am = _CS_ASM_NAME.search(csproj[p])
            assemblies.setdefault(am.group("n") if am else p.rsplit("/", 1)[-1][:-len(".csproj")], []).append(p)
    cs_types, cs_global = _cs_index(paths, sources)
    cs_projects, cs_visible = _cs_projects(csproj)
    return {"cs_types": cs_types, "cs_global": cs_global, "cs_projects": cs_projects,
            "cs_visible": cs_visible, "cs_assemblies": {k: tuple(v) for k, v in assemblies.items()}}
