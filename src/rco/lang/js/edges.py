"""Import edges of one JS/TS file, and the repo facts they need (rules in rco.lang.js)."""
from __future__ import annotations

import json
import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _norm
from rco.core.modules import dir_of
from rco.lang.js.extract import JS_EXT
from rco.lang.literals import call_literals
from rco.lang.resolve_path import first_in, join_dir, with_exts

_JS_SPEC = re.compile(
    r"""(?:\bimport\s+(?:type\s+)?(?:[\w$*{}\s,]+?\s+from\s+)?|\bexport\s+(?:type\s+)?[\w$*{}\s,]+?\s+from\s+"""
    r"""|\brequire\s*\(\s*|\bimport\s*\(\s*)(["'])(?P<spec>[^"'\n]+)\1""")
_JS_MOCK = re.compile(r"\b(?:jest|vi)\s*\.\s*(?:mock|doMock|requireActual)\s*\(")
_JS_GLOB = re.compile(r"\bimport\s*\.\s*meta\s*\.\s*glob\s*\(")
_GLOB_SYNTAX = re.compile(r"[{}\[\]()!+@]")


def _js_candidates(base: str) -> list[str]:
    out = with_exts(base, JS_EXT)
    stem, ext = posixpath.splitext(base)
    if ext in (".js", ".mjs", ".cjs", ".jsx"):  # TS sources imported with a .js suffix
        out += [stem + e for e in (".ts", ".tsx", ".mts", ".cts")]
    return out


def _spec_target(path: str, spec: str, f: RepoFacts) -> str | None:
    """The repo file a module specifier names from `path`, or None."""
    spec = spec.split("?", 1)[0].split("#", 1)[0]
    if spec.startswith("."):
        base = join_dir(dir_of(path), spec)
    else:
        parts = spec.split("/")
        name = "/".join(parts[:2]) if spec.startswith("@") else parts[0]
        root = f.js_packages.get(name)
        if root is None:
            return None
        rest = "/".join(parts[2:] if spec.startswith("@") else parts[1:])
        if not rest:
            bases = ([f.js_mains[name]] if name in f.js_mains else []) + [
                _norm(posixpath.join("" if root == "." else root, x)) for x in ("index", "src/index")]
            return first_in([c for b in bases if b for c in _js_candidates(b)], f.paths)
        base = join_dir(root, rest)
    return first_in(_js_candidates(base), f.paths) if base is not None else None


def _glob_regex(pattern: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        else:
            out.append("[^/]*" if pattern[i] == "*" else "[^/]" if pattern[i] == "?" else re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def _glob_targets(path: str, pattern: str, f: RepoFacts) -> list[str]:
    """JS and TS files a literal `import.meta.glob("./dir/*.ts")` matches: a relative pattern of
    `*`, `**` and `?` only; one with braces, classes or negation reads as nothing."""
    if not pattern.startswith(("./", "../")) or _GLOB_SYNTAX.search(pattern):
        return []
    full = join_dir(dir_of(path), pattern)
    if full is None:
        return []
    fixed = full.split("*", 1)[0].split("?", 1)[0].rpartition("/")[0]
    rx = _glob_regex(full)
    return sorted(p for p in f.paths if p != path and p.endswith(JS_EXT)
                  and (not fixed or p.startswith(fixed + "/")) and rx.match(p))


def _js(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "js")
    hits: set[str] = set()
    specs = [m.group("spec") for m in _JS_SPEC.finditer(s.nc) if s.code[m.start()] == s.nc[m.start()]]
    if "mock" in text or "requireActual" in text:  # jest.mock("./x"), vi.mock("./x"): the module a test replaces
        specs += call_literals(s, _JS_MOCK, quotes="\"'")
    for spec in specs:
        hit = _spec_target(path, spec, f)
        if hit:
            hits.add(hit)
    if "glob" in text:
        for pattern in call_literals(s, _JS_GLOB, quotes="\"'"):
            hits.update(_glob_targets(path, pattern, f))
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """package.json name -> its directory, and -> its main or module entry."""
    js: dict[str, str] = {}
    mains: dict[str, str] = {}
    for p in sorted(paths):
        if p.rsplit("/", 1)[-1] != "package.json" or p not in sources:
            continue
        d = dir_of(p)
        try:
            obj = json.loads(textio.decode_outside(sources[p], strip_bom=True))
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            js.setdefault(obj["name"], d)
            for key in ("module", "main"):
                entry = obj.get(key)
                if isinstance(entry, str) and entry.strip():
                    tgt = _norm(posixpath.join("" if d == "." else d, entry.strip()))
                    if tgt:
                        mains.setdefault(obj["name"], tgt)
                    break
    return {"js_packages": js, "js_mains": mains}
