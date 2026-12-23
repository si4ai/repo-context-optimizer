"""Import edges of one PHP file, and the repo facts they need (rules in rco.lang.php)."""
from __future__ import annotations

import json
import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import match_brace, scan
from rco.lang.facts import RepoFacts, _common_dirs, _norm
from rco.lang.literals import string_literals
from rco.core.modules import dir_of

_PHP_ID = r"[A-Za-z_\x80-\uffff][\w\x80-\uffff]*"
_PHP_NS = re.compile(rf"\bnamespace\s+(?P<name>{_PHP_ID}(?:\\{_PHP_ID})*)\s*[;{{]")
_PHP_TYPE = re.compile(rf"(?<![:\w$>\\])(?P<kw>class|interface|trait|enum)\s+(?P<name>{_PHP_ID})")
_PHP_FUNC = re.compile(rf"(?<![\w$])function[ \t]+&?[ \t]*(?P<name>{_PHP_ID})[ \t]*\(")
_PHP_USE = re.compile(rf"^[ \t]*use[ \t]+(?:(?P<kind>function|const)[ \t]+)?(?P<body>[^;]+);", re.M)
_PHP_REQ = re.compile(r"\b(?:require|include)(?:_once)?\b\s*\(?\s*(?:(?P<dir>__DIR__)\s*\.\s*)?(?P<q>['\"])(?P<path>[^'\"$]+)(?P=q)\s*\)?\s*;")
_PHP_NAME = re.compile(rf"\\?{_PHP_ID}(?:\\{_PHP_ID})*")
_PHP_FQCN = re.compile(rf"\\?{_PHP_ID}(?:\\{_PHP_ID})+")
_PHP_PLAIN_DQ = re.compile(r'(?:[^\\$]|\\\\|\\[^nrtvef$"xu0-7\\])*')  # a double quoted string with no escape or variable


def _composer_psr4(d: str, text: str) -> list[tuple[str, str]]:
    """(prefix, directory) pairs from a composer.json: autoload and autoload-dev psr-4."""
    try:
        obj = json.loads(text)
    except ValueError:
        return []
    out: list[tuple[str, str]] = []
    if not isinstance(obj, dict):
        return out
    for key in ("autoload", "autoload-dev"):
        sect = obj.get(key)
        maps = sect.get("psr-4") if isinstance(sect, dict) else None
        if not isinstance(maps, dict):
            continue
        for prefix, dirs in maps.items():
            for sub in ([dirs] if isinstance(dirs, str) else dirs if isinstance(dirs, list) else []):
                if isinstance(sub, str) and isinstance(prefix, str):
                    tgt = _norm(posixpath.join("" if d == "." else d, sub))
                    if tgt is not None:
                        out.append((prefix.rstrip("\\") + "\\" if prefix else "", "." if tgt == "." else tgt))
    return out


def _php_type_bodies(code: str) -> tuple[tuple[int, int], ...]:
    """Spans of class, interface, trait and enum bodies, so a method is not a function."""
    out: list[tuple[int, int]] = []
    for m in _PHP_TYPE.finditer(code):
        if m.group("name") in ("extends", "implements") or code[:m.start()].rstrip().endswith("new"):
            continue
        o = code.find("{", m.end())
        semi = code.find(";", m.end())
        if o < 0 or (0 <= semi < o):
            continue
        out.append((o, match_brace(code, o)))
    return tuple(out)


def _php_file_facts(text: str):
    """(namespace, declared fq names, uses, requires): uses are (kind, alias, fq); requires (dir?, path)."""
    def compute():
        code = scan(text, "php").code
        nss = [(m.start(), m.group("name")) for m in _PHP_NS.finditer(code)]

        def ns_at(pos: int) -> str:
            cur = ""
            for at, nm in nss:
                if at > pos:
                    break
                cur = nm
            return cur

        def fq(pos: int, name: str) -> str:
            ns = ns_at(pos)
            return f"{ns}\\{name}" if ns else name
        decls = [fq(m.start(), m.group("name")) for m in _PHP_TYPE.finditer(code)
                 if m.group("name") not in ("extends", "implements") and not code[:m.start()].rstrip().endswith("new")]
        bodies = _php_type_bodies(code)
        decls += [fq(m.start(), m.group("name")) + "()" for m in _PHP_FUNC.finditer(code)
                  if not any(a <= m.start() < b for a, b in bodies)]
        uses: list[tuple[str, str, str]] = []
        for m in _PHP_USE.finditer(code):
            body = re.sub(r"\s+", " ", m.group("body")).strip()
            if body.startswith("(") or " function" in body[:1] :
                continue
            kind = m.group("kind") or "class"
            gm = re.match(r"(?P<pre>[^{]*?)\\?\s*\{(?P<items>.*)\}\s*$", body)
            items = []
            if gm:
                pre = gm.group("pre").strip().strip("\\")
                for it in gm.group("items").split(","):
                    it = it.strip()
                    k2 = kind
                    mm = re.match(r"(function|const)\s+(.*)", it)
                    if mm:
                        k2, it = mm.group(1), mm.group(2)
                    if it:
                        items.append((k2, pre + "\\" + it.strip("\\")))
            else:
                items = [(kind, it.strip().strip("\\")) for it in body.split(",") if it.strip()]
            for k2, it in items:
                am = re.match(rf"(?P<n>{_PHP_ID}(?:\\{_PHP_ID})*)(?:\s+as\s+(?P<a>{_PHP_ID}))?$", it)
                if am:
                    uses.append((k2, am.group("a") or am.group("n").rsplit("\\", 1)[-1], am.group("n")))
        reqs = tuple((bool(m.group("dir")), m.group("path")) for m in _PHP_REQ.finditer(scan(text, "php").nc))
        first = nss[0][1] if nss else ""
        return first, tuple(dict.fromkeys(decls)), tuple(uses), reqs
    from rco.core import memo
    from rco.store.facts import cached_facts
    return memo.cached("php_facts", text, lambda: cached_facts("php_facts", text, compute))


def _php_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Namespace heads (vendor and package; the vendor alone for a two-segment name; a global class as written) a PHP file's use lines name
    that no PSR-4 prefix or declaration of the repo answers to. The uses are the ones
    _php_file_facts already read for the edges."""
    own = f.derived("php_roots", lambda: frozenset(
        [p.strip("\\").split("\\")[0] for p, _d in f.php_psr4] + [k.split("\\")[0] for k in f.php_decls]))
    out: set[str] = set()
    for _kind, _alias, fq in _php_file_facts(text)[2]:
        parts = fq.strip("\\").split("\\")
        if parts[0] not in own:
            out.add("\\".join(parts[: 2 if len(parts) > 2 else 1]))
    return out


def _class_string(quote: str, body: str) -> str | None:
    """The class a whole string spells: 'App\\Foo\\Bar' or "App\\\\Foo\\\\Bar"; None for any other string."""
    if quote == '"' and not _PHP_PLAIN_DQ.fullmatch(body):
        return None
    name = body.replace("\\\\", "\\")
    return name.lstrip("\\") if _PHP_FQCN.fullmatch(name) else None


def _php_psr4_file(fq: str, f: RepoFacts) -> str | None:
    for prefix, d in f.php_psr4:
        if fq.startswith(prefix) and len(fq) > len(prefix):
            cand = _norm(posixpath.join("" if d == "." else d, fq[len(prefix):].replace("\\", "/") + ".php"))
            if cand in f.paths:
                return cand
    return None


def _php_class(fq: str, f: RepoFacts, here: str) -> list[str]:
    """Files of a class, interface, trait or enum: composer psr-4 first, then the declaring file."""
    got = _php_psr4_file(fq, f)
    if got:
        return [got]
    hits = f.php_decls.get(fq, ())
    if len(hits) <= 1:
        return list(hits)
    best = max(_common_dirs(dir_of(c), here) for c in hits)
    return sorted(c for c in hits if _common_dirs(dir_of(c), here) == best)


def _php(path: str, text: str, f: RepoFacts) -> set[str]:
    here = dir_of(path)
    ns, _decls, uses, reqs = _php_file_facts(text)
    hits: set[str] = set()
    alias: dict[str, str] = {}
    for kind, al, fq in uses:
        if kind == "class":
            alias[al] = fq
            hits.update(_php_class(fq, f, here))
        elif kind == "function":
            hits.update(_php_class(fq + "()", f, here))
    if f.php_shorts:
        code = scan(text, "php").code
        for m in _PHP_NAME.finditer(code):
            tok = m.group(0)
            if tok.rsplit("\\", 1)[-1] not in f.php_shorts:
                continue
            if tok.startswith("\\"):
                fq = tok[1:]
            else:
                first, _, rest = tok.partition("\\")
                if first in alias:
                    fq = alias[first] + ("\\" + rest if rest else "")
                else:
                    fq = f"{ns}\\{tok}" if ns else tok
            hits.update(_php_class(fq, f, here))
    if f.php_shorts and "\\" in text:  # a class named by a whole string: 'App\\Foo', "App\\\\Foo"
        for quote, body in string_literals(scan(text, "php")):
            fq = _class_string(quote, body)
            if fq and fq.rsplit("\\", 1)[-1] in f.php_shorts:
                hits.update(_php_class(fq, f, here))
    for rel_dir, rel in reqs:  # literal require/include paths
        base = here if rel_dir or not rel.startswith("/") else ""
        tgt = _norm(posixpath.join("" if base == "." else base, rel.lstrip("/") if rel_dir else rel))
        if tgt in f.paths:
            hits.add(tgt)
        elif not rel_dir and _norm(rel) in f.paths:
            hits.add(_norm(rel))
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """composer.json psr-4 prefixes, and the classes and functions each .php file declares."""
    psr4: list[tuple[str, str]] = []
    for p in sorted(paths):
        if p.rsplit("/", 1)[-1] == "composer.json" and p in sources:
            psr4 += _composer_psr4(dir_of(p), textio.decode_outside(sources[p], strip_bom=True))
    decls: dict[str, list[str]] = {}
    for p in sorted(paths):
        if p.endswith(".php") and p in sources:
            for fq in _php_file_facts(textio.decode_outside(sources[p], strip_bom=True))[1]:
                decls.setdefault(fq, []).append(p)
    php_decls = {k: tuple(v) for k, v in decls.items()}
    return {"php_psr4": tuple(sorted(set(psr4), key=lambda x: (-len(x[0]), x))), "php_decls": php_decls,
            "php_shorts": frozenset(k.rsplit("\\", 1)[-1] for k in php_decls)}
