"""Edges of one Dockerfile or Compose file, and the repo facts they need (rules in rco.lang.docker)."""
from __future__ import annotations

import bisect
import fnmatch
import re
from functools import lru_cache
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.docker.parse import flags, instructions, is_compose, yaml_load
from rco.lang.facts import RepoFacts
from rco.lang.resolve_path import join_dir

_URL = re.compile(r"^[a-zA-Z][\w+.-]*://|^git@")
_GLOB = re.compile(r"[*?\[]")


@lru_cache(maxsize=4)
def _sorted(paths: frozenset[str]) -> tuple[str, ...]:
    return tuple(sorted(paths))


def _under(d: str, paths: frozenset[str]) -> list[str]:
    """Every repo file under directory d."""
    s = _sorted(paths)
    pre = d + "/"
    out = []
    for p in s[bisect.bisect_left(s, pre):]:
        if not p.startswith(pre):
            break
        out.append(p)
    return out


def _source(ctx: str, src: str, paths: frozenset[str]) -> list[str]:
    """Repo files one COPY/ADD source names inside build context ctx."""
    p = join_dir(ctx, src.lstrip("/"))
    if p is None or p == "." or p == ctx:
        return []  # the context root: the whole context, not an edge
    if _GLOB.search(src):  # Docker's match: `*` stays inside one path segment
        d = dir_of(p)
        pool = _under(d, paths) if d != "." else _sorted(paths)
        rx = re.compile(fnmatch.translate(p).replace(".*", "[^/]*"))
        depth = p.count("/") + 1
        return [q for q in pool if rx.match("/".join(q.split("/")[:depth]))]
    if p in paths:
        return [p]
    return _under(p, paths)


def contexts(path: str, f: RepoFacts) -> list[str]:
    """Build contexts to try for a Dockerfile: Compose's, its directory, the repo root."""
    out = list(f.docker_contexts.get(path, ()))
    for c in (dir_of(path), "."):
        if c not in out:
            out.append(c)
    return out


def _dockerfile(path: str, text: str, f: RepoFacts) -> set[str]:
    hits: set[str] = set()
    ctxs = contexts(path, f)
    for ins in instructions(text):
        if ins.word not in ("COPY", "ADD"):
            continue
        opts, words = flags(ins.args)
        if "from" in opts or len(words) < 2:
            continue
        for src in words[:-1]:
            if _URL.match(src) or "$" in src or src.startswith("<<"):
                continue
            for ctx in ctxs:
                got = _source(ctx, src, f.paths)
                if got:
                    hits.update(got)
                    break
    return hits


def _builds(path: str, doc: object) -> list[tuple[str, str]]:
    """(context dir, Dockerfile path) of each service that builds, from one Compose file."""
    if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict):
        return []
    here = dir_of(path)
    out = []
    for svc in doc["services"].values():
        b = svc.get("build") if isinstance(svc, dict) else None
        if not b:
            continue
        ctx, dfile = (str(b.get("context") or "."), str(b.get("dockerfile") or "Dockerfile")) \
            if isinstance(b, dict) else (str(b), "Dockerfile")
        if _URL.match(ctx) or "$" in ctx or "$" in dfile:
            continue
        c = join_dir(here, ctx)
        if c is None:
            continue
        d = join_dir(c, dfile)
        if d is not None:
            out.append((c, d))
    return out


def _named_files(path: str, doc: object) -> list[str]:
    """env_file, include and extends.file paths of one Compose file, relative to it."""
    if not isinstance(doc, dict):
        return []
    names: list[str] = []
    inc = doc.get("include")
    for item in (inc if isinstance(inc, list) else [inc] if inc else []):
        p = item.get("path") if isinstance(item, dict) else item
        names.extend(str(x) for x in (p if isinstance(p, list) else [p]) if x)
    services = doc.get("services")
    for svc in (services.values() if isinstance(services, dict) else ()):
        if not isinstance(svc, dict):
            continue
        env = svc.get("env_file")
        for e in (env if isinstance(env, list) else [env] if env else []):
            p = e.get("path") if isinstance(e, dict) else e
            if p:
                names.append(str(p))
        ext = svc.get("extends")
        if isinstance(ext, dict) and ext.get("file"):
            names.append(str(ext["file"]))
    here = dir_of(path)
    return [p for n in names if "$" not in n and (p := join_dir(here, n)) is not None]


def _compose(path: str, text: str, f: RepoFacts) -> set[str]:
    doc = yaml_load(text)
    hits = {d for _c, d in _builds(path, doc) if d in f.paths}
    hits.update(p for p in _named_files(path, doc) if p in f.paths)
    return hits


def edges(path: str, text: str, f: RepoFacts) -> set[str]:
    return _compose(path, text, f) if is_compose(path) else _dockerfile(path, text, f)


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Dockerfile path -> the build contexts Compose files give it."""
    ctx: dict[str, set[str]] = {}
    for p in sorted(sources):
        if is_compose(p):
            doc = yaml_load(textio.decode_outside(sources[p], strip_bom=True))
            for c, d in _builds(p, doc):
                ctx.setdefault(d, set()).add(c)
    return {"docker_contexts": {d: tuple(sorted(cs)) for d, cs in sorted(ctx.items())}} if ctx else {}


def calls(body: str) -> set[str]:
    """Docker files declare no functions, so a body calls nothing."""
    return set()

def externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """base images from Dockerfile FROM lines (excluding scratch and local stage aliases) and Compose image:."""
    out: set[str] = set()
    if is_compose(path):
        doc = yaml_load(text)
        if isinstance(doc, dict) and isinstance(doc.get("services"), dict):
            for svc in doc["services"].values():
                if isinstance(svc, dict) and isinstance(svc.get("image"), str) and svc["image"].strip():
                    out.add(svc["image"].strip())
        return out
    stages: set[str] = set()
    for ins in instructions(text):
        if ins.word != "FROM":
            continue
        _, words = flags(ins.args)
        if not words:
            continue
        img = words[0]
        if img.lower() != "scratch" and img not in stages and not img.startswith("$"):
            out.add(img)
        if len(words) >= 3 and words[1].upper() == "AS":
            stages.add(words[2])
    return out
