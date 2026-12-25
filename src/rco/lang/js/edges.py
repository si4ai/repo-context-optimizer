"""Import edges of one JS/TS file, and the repo facts they need (rules in rco.lang.js)."""
from __future__ import annotations

import json
import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import Scan, scan
from rco.lang.facts import RepoFacts, _norm
from rco.core.modules import dir_of
from rco.lang.js.extract import JS_EXT
from rco.lang.literals import call_literals
from rco.lang.resolve_path import first_in, join_dir, with_exts

_JS_SPEC = re.compile(
    r"""(?:\bimport\s+(?:type\s+)?(?:[\w$*{}\s,]+?\s+from\s+)?|\bexport\s+(?:type\s+)?[\w$*{}\s,]+?\s+from\s+"""
    r"""|\brequire\s*\(\s*|\bimport\s*\(\s*)(["'])(?P<spec>[^"'\n]+)\1""")
_JS_MOCK = re.compile(r"\b(?:jest|vi)\s*\.\s*(?:mock|doMock|requireActual)\s*\(")
_JS_RESOLVE = re.compile(r"\brequire\s*\.\s*resolve\s*\(")
_JS_NEW_URL = re.compile(r"""\bnew\s+URL\s*\(\s*(["'])(?P<spec>\.{1,2}/[^"'\n]+)\1\s*,\s*import\s*\.\s*meta\s*\.\s*url\b""")
_JS_GLOB = re.compile(r"\bimport\s*\.\s*meta\s*\.\s*glob\s*\(")
_GLOB_SYNTAX = re.compile(r"[\[\]()!+@]")


def _js_candidates(base: str) -> list[str]:
    out = with_exts(base, JS_EXT)
    stem, ext = posixpath.splitext(base)
    if ext in (".js", ".mjs", ".cjs", ".jsx"):  # TS sources imported with a .js suffix
        out += [stem + e for e in (".ts", ".tsx", ".mts", ".cts")]
    return out


def _config_for(path: str, table: Mapping[str, object]) -> object | None:
    """The entry of the nearest directory at or above path that has one."""
    d = dir_of(path)
    while True:
        if d in table:
            return table[d]
        if d == ".":
            return None
        d = dir_of(d)


def _mapped(entries: tuple[tuple[str, tuple[str, ...]], ...], key: str, paths: frozenset[str]) -> str | None:
    """The repo file a package.json exports or imports map, or a tsconfig paths map, sends key to.

    An exact key wins; else the pattern with the longest text before its one *. The first target
    that is a repo file (a .js name may be a .ts file, a directory its index) is the answer."""
    best: tuple[int, str, tuple[str, ...]] | None = None
    for k, targets in entries:
        if "*" in k:
            pre, post = k.split("*", 1)
            if (key.startswith(pre) and key.endswith(post) and len(key) >= len(pre) + len(post)
                    and (best is None or len(pre) > best[0])):
                best = (len(pre), key[len(pre):len(key) - len(post)], targets)
        elif k == key:
            best = (len(key) + 1, "", targets)
            break
    if best is None:
        return None
    for target in best[2]:
        hit = first_in(_js_candidates(target.replace("*", best[1])), paths)
        if hit:
            return hit
    return None


def _ts_matches(rel: str, pattern: str) -> bool:
    """true when a path relative to a tsconfig directory matches an include or exclude glob."""
    pat = pattern.strip().removeprefix("./").rstrip("/")
    if not pat:
        return False
    if "*" not in pat and "?" not in pat:
        return rel == pat or rel.startswith(pat + "/")
    return bool(_glob_regex(pat).match(rel))


def _in_ts_scope(path: str, cfg_dir: str, scopes: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]) -> bool:
    """true when path is inside a tsconfig include/exclude scope (default: all files under cfg_dir)."""
    scope = scopes.get(cfg_dir)
    if not scope:
        return True
    inc, exc = scope
    rel = path if cfg_dir == "." else (path[len(cfg_dir) + 1:] if path.startswith(cfg_dir + "/") else path)
    if exc and any(_ts_matches(rel, g) for g in exc):
        return False
    if inc and not any(_ts_matches(rel, g) for g in inc):
        return False
    return True


def _alias_target(path: str, spec: str, f: RepoFacts) -> str | None:
    """a tsconfig or jsconfig paths alias, then its baseUrl, for a bare specifier."""
    d = dir_of(path)
    while True:
        cfg = f.js_aliases.get(d)
        if cfg is not None and _in_ts_scope(path, d, f.js_alias_scopes):
            base_url, patterns = cfg  # type: ignore[misc]
            hit = _mapped(patterns, spec, f.paths)
            if hit:
                return hit
            if base_url:
                full = join_dir(base_url, spec)
                hit = first_in(_js_candidates(full), f.paths) if full is not None else None
                if hit:
                    return hit
        if d == ".":
            return None
        d = dir_of(d)


def _spec_target(path: str, spec: str, f: RepoFacts) -> str | None:
    """The repo file a module specifier names from `path`, or None."""
    spec = spec.split("?", 1)[0].split("#", 1)[0] if not spec.startswith("#") else spec
    if spec.startswith("."):
        base = join_dir(dir_of(path), spec)
        return first_in(_js_candidates(base), f.paths) if base is not None else None
    if spec.startswith("#"):  # a package.json imports key, from the nearest package.json that has one
        entries = _config_for(path, f.js_imports)
        return _mapped(entries, spec, f.paths) if entries else None  # type: ignore[arg-type]
    hit = _alias_target(path, spec, f)
    if hit:
        return hit
    parts = spec.split("/")
    name = "/".join(parts[:2]) if spec.startswith("@") else parts[0]
    root = f.js_packages.get(name)
    if root is None:
        return None
    rest = "/".join(parts[2:] if spec.startswith("@") else parts[1:])
    if name in f.js_exports:
        hit = _mapped(f.js_exports[name], "./" + rest if rest else ".", f.paths)
        if hit:
            return hit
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


def _expand_braces(pattern: str) -> list[str]:
    """expand `{a,b}` alternatives in a glob pattern (bounded to avoid blowup)."""
    m = re.search(r"\{([^{}]+)\}", pattern)
    if not m:
        return [pattern]
    out: list[str] = []
    for alt in m.group(1).split(","):
        for x in _expand_braces(pattern[:m.start()] + alt + pattern[m.end():]):
            out.append(x)
            if len(out) >= 32:
                return out
    return out


def _glob_targets(path: str, pattern: str, f: RepoFacts) -> list[str]:
    """JS and TS files a literal `import.meta.glob(...)` pattern matches (`*`, `**`, `?`, `{a,b}`)."""
    if not pattern.startswith(("./", "../")) or _GLOB_SYNTAX.search(pattern):
        return []
    hits: set[str] = set()
    for pat in _expand_braces(pattern):
        if "{" in pat or "}" in pat:
            continue
        full = join_dir(dir_of(path), pat)
        if full is None:
            continue
        fixed = full.split("*", 1)[0].split("?", 1)[0].rpartition("/")[0]
        rx = _glob_regex(full)
        hits.update(p for p in f.paths if p != path and p.endswith(JS_EXT)
                    and (not fixed or p.startswith(fixed + "/")) and rx.match(p))
    return sorted(hits)


def _glob_literals(s: Scan) -> list[str]:
    """first-argument string or array of strings passed to `import.meta.glob(...)`."""
    from rco.lang.engine import match_paren
    out: list[str] = []
    for m in _JS_GLOB.finditer(s.code):
        o = m.end() - 1
        end = match_paren(s.code, o)
        if end <= o:
            continue
        arg = s.nc[o + 1:end].strip()
        if arg.startswith("["):
            close = arg.find("]")
            if close > 0:
                for sm in re.finditer(r"""(["'])([^"'\n]+)\1""", arg[1:close]):
                    out.append(sm.group(2))
        else:
            sm = re.match(r"""(["'])([^"'\n]+)\1""", arg)
            if sm:
                out.append(sm.group(2))
    return out


def _specs(text: str) -> tuple[Scan, list[str]]:
    """The scan of a JS/TS file and the module specifiers it names: the one pass the edge rule
    and the external-import rule both read (scan is kept per run, rco.core.memo)."""
    s = scan(text, "js")
    specs = [m.group("spec") for m in _JS_SPEC.finditer(s.nc) if s.code[m.start()] == s.nc[m.start()]]
    if "mock" in text or "requireActual" in text:  # jest.mock("./x"), vi.mock("./x"): the module a test replaces
        specs += call_literals(s, _JS_MOCK, quotes="\"'")
    if "resolve" in text:  # require.resolve("./x")
        specs += call_literals(s, _JS_RESOLVE, quotes="\"'")
    if "import.meta.url" in text:  # new URL("./x", import.meta.url)
        specs += [m.group("spec") for m in _JS_NEW_URL.finditer(s.nc) if s.code[m.start()] == s.nc[m.start()]]
    return s, specs


def package_name(spec: str) -> str:
    """The package a bare specifier names: `@scope/pkg` or `pkg` (`node:fs` as written); "" for a path,
    an alias or a URL."""
    if spec.startswith((".", "/", "#", "~", "@/", "$")) or "://" in spec or spec.startswith(("data:", "virtual:")):
        return ""
    if spec.startswith("node:"):
        return spec
    parts = spec.split("/")
    name = "/".join(parts[:2]) if spec.startswith("@") and len(parts) > 1 else parts[0]
    return name if re.match(r"@?[\w.-]", name) else ""


def _js_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Packages a JS/TS file imports that resolve to no file or workspace package of the repo."""
    _, specs = _specs(text)
    out: set[str] = set()
    for spec in specs:
        name = package_name(spec)
        if name and name not in f.js_packages and not _spec_target(path, spec, f):
            out.add(name)
    return out


def _js(path: str, text: str, f: RepoFacts) -> set[str]:
    s, specs = _specs(text)
    hits: set[str] = set()
    for spec in specs:
        hit = _spec_target(path, spec, f)
        if hit:
            hits.add(hit)
    if "glob" in text:
        for pattern in _glob_literals(s):
            hits.update(_glob_targets(path, pattern, f))
    return hits


def _jsonc(data: bytes) -> object | None:
    """A JSON file that may hold comments and trailing commas (tsconfig), or None."""
    s = scan(textio.decode_outside(data, strip_bom=True), "js")
    out = list(s.nc)
    for m in re.finditer(r",(?=\s*[}\]])", s.code):
        out[m.start()] = " "
    try:
        return json.loads("".join(out))
    except ValueError:
        return None


_CHAIN_MAX = 5


def _resolve_extends(p: str, e: str, packages: Mapping[str, str], sources: Mapping[str, bytes], mains: Mapping[str, str] | None = None) -> str | None:
    """resolve a tsconfig extends target: relative path or workspace package specifier."""
    if e.startswith("."):
        q = join_dir(dir_of(p), e if e.endswith(".json") else e + ".json")
        if q and q in sources:
            return q
        q2 = join_dir(dir_of(p), e.rstrip("/") + "/tsconfig.json")
        return q2 if q2 and q2 in sources else None
    parts = e.split("/")
    pkg = "/".join(parts[:2]) if e.startswith("@") and len(parts) > 1 else parts[0]
    root = packages.get(pkg)
    if root is None:
        return None
    rest = "/".join(parts[2:] if e.startswith("@") else parts[1:])
    if not rest and mains and pkg in mains and mains[pkg] in sources:
        return mains[pkg]
    cands = ([rest if rest.endswith(".json") else rest + ".json", rest.rstrip("/") + "/tsconfig.json"]
             if rest else ["tsconfig.json"])
    for c in cands:
        q = join_dir(root, c)
        if q and q in sources:
            return q
    return None


def _chain(p: str, sources: Mapping[str, bytes], packages: Mapping[str, str] | None = None, depth: int = 0, mains: Mapping[str, str] | None = None) -> list[tuple[str, dict]]:
    """a tsconfig and the relative or workspace-package configs it extends, base first."""
    obj = _jsonc(sources[p]) if p in sources else None
    if not isinstance(obj, dict):
        return []
    out: list[tuple[str, dict]] = []
    ext = obj.get("extends")
    pkgs = packages or {}
    for e in ext if isinstance(ext, list) else [ext]:
        if isinstance(e, str) and depth < _CHAIN_MAX:
            q = _resolve_extends(p, e, pkgs, sources, mains)
            if q and q != p:
                out += _chain(q, sources, pkgs, depth + 1, mains)
    return out + [(p, obj)]


def _options(chain: list[tuple[str, dict]], base_url: str | None, paths_dir: str,
             patterns: dict[str, list[str]]) -> tuple[str | None, str, dict[str, list[str]]]:
    """Merge a config chain: the last baseUrl wins, and a paths map replaces the one before it."""
    for q, obj in chain:
        co = obj.get("compilerOptions")
        if not isinstance(co, dict):
            continue
        if isinstance(co.get("baseUrl"), str):
            base_url = join_dir(dir_of(q), co["baseUrl"])
        if isinstance(co.get("paths"), dict):
            paths_dir = dir_of(q)
            patterns = {k: [t for t in v if isinstance(t, str)] for k, v in co["paths"].items()
                        if isinstance(v, list)}
    return base_url, paths_dir, patterns


def _references(p: str, obj: dict) -> list[str]:
    """The tsconfig files a solution-style config points at ("references": [{"path": ...}])."""
    out: list[str] = []
    for r in obj.get("references") or []:
        if isinstance(r, dict) and isinstance(r.get("path"), str):
            ref = r["path"]
            q = join_dir(dir_of(p), ref if ref.endswith(".json") else ref.rstrip("/") + "/tsconfig.json")
            if q and q != p:
                out.append(q)
    return out


def _alias_entry(p: str, sources: Mapping[str, bytes], packages: Mapping[str, str] | None = None, mains: Mapping[str, str] | None = None
                 ) -> tuple[tuple[str, tuple[tuple[str, tuple[str, ...]], ...]], tuple[tuple[str, ...], tuple[str, ...]]] | None:
    """((baseUrl or "", paths entries), (include globs, exclude globs)) for a tsconfig.

    a config with no paths of its own takes those of the configs it references."""
    pkgs = packages or {}
    chain = _chain(p, sources, pkgs, 0, mains)
    base_url, paths_dir, patterns = _options(chain, None, "", {})
    if chain and not patterns:
        for ref in _references(p, chain[-1][1]):
            b, d, got = _options(_chain(ref, sources, pkgs, 0, mains), None, "", {})
            if got:
                base_url, paths_dir, patterns = base_url or b, d, got
                break
    if base_url is None and not patterns:
        return None
    root = base_url if base_url is not None else paths_dir
    entries = tuple((k, tuple(x for t in v for x in [join_dir(root, t)] if x)) for k, v in patterns.items())
    leaf = chain[-1][1] if chain else {}
    inc = tuple(x for x in (leaf.get("include") or ()) if isinstance(x, str))
    exc = tuple(x for x in (leaf.get("exclude") or ()) if isinstance(x, str))
    return (base_url or "", entries), (inc, exc)


def _flatten(v: object) -> list[str]:
    """The target strings of an exports or imports value, in order; the types condition is not code."""
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [x for i in v for x in _flatten(i)]
    if isinstance(v, dict):
        return [x for k, i in v.items() if k != "types" for x in _flatten(i)]
    return []


def _targets(d: str, v: object) -> tuple[str, ...]:
    return tuple(x for t in _flatten(v) if t.startswith("./") for x in [join_dir(d, t)] if x)


def _exports_entries(d: str, v: object) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if isinstance(v, dict) and any(k.startswith(".") for k in v):
        return tuple((k, _targets(d, x)) for k, x in v.items() if k.startswith("."))
    return ((".", _targets(d, v)),) if isinstance(v, (str, list, dict)) else ()


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """package.json name -> its directory, its main or module entry and its exports map; a
    package.json directory -> its imports map; a tsconfig or jsconfig directory -> its aliases."""
    js: dict[str, str] = {}
    mains: dict[str, str] = {}
    exports: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {}
    imports: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {}
    aliases: dict[str, tuple[str, tuple[tuple[str, tuple[str, ...]], ...]]] = {}
    alias_scopes: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
    tsconfigs: list[tuple[str, str]] = []
    for p in sorted(paths):
        name = p.rsplit("/", 1)[-1]
        if name in ("tsconfig.json", "jsconfig.json") and p in sources:
            tsconfigs.append((p, name))
            continue
        if name != "package.json" or p not in sources:
            continue
        d = dir_of(p)
        try:
            obj = json.loads(textio.decode_outside(sources[p], strip_bom=True))
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("imports"), dict):
            got = tuple((k, _targets(d, x)) for k, x in obj["imports"].items() if k.startswith("#"))
            if got:
                imports[d] = got
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            js.setdefault(obj["name"], d)
            if "exports" in obj and obj["name"] not in exports:
                got = _exports_entries(d, obj["exports"])
                if got:
                    exports[obj["name"]] = got
            for key in ("module", "main"):
                entry = obj.get(key)
                if isinstance(entry, str) and entry.strip():
                    tgt = _norm(posixpath.join("" if d == "." else d, entry.strip()))
                    if tgt:
                        mains.setdefault(obj["name"], tgt)
                    break
    for p, name in tsconfigs:
        got_ae = _alias_entry(p, sources, js, mains)
        if got_ae is not None and (name == "tsconfig.json" or dir_of(p) not in aliases):
            aliases[dir_of(p)], scope = got_ae
            if scope[0] or scope[1]:
                alias_scopes[dir_of(p)] = scope
    return {"js_packages": js, "js_mains": mains, "js_exports": exports, "js_imports": imports,
            "js_aliases": aliases, "js_alias_scopes": alias_scopes}
