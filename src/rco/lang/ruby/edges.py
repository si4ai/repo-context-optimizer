"""Import edges of one Ruby file, and the repo facts they need (spec in rco.registry)."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.core.reader import BaseReader
from rco.core.sources import Sources
from rco.lang.engine import line_starts, ruby_blocks
from rco.lang.facts import RepoFacts, _common_dirs, _norm
from rco.lang.literals import PLAIN, literal_arg
from rco.lang.ruby.extract import _CLASS, _MODULE, _SINGLETON, RUBY_EXT, ruby_scan

_LOADER = re.compile(r"(?<![\w.:@$])(?P<kw>require_relative|require|load|autoload)(?![\w?!:])")
_AUTOLOAD_NAME = re.compile(r"[ \t]*\(?[ \t]*(?::\w+|['\"]\w+['\"])[ \t]*,")
_BASE = r"(?P<base>__dir__|__FILE__|File\.dirname\(\s*__FILE__\s*\))"
_LIT = re.compile(r"[ \t]*\(?[ \t]*(?P<q>['\"])(?P<p>[^'\"\n]*)(?P=q)")
_EXPAND = re.compile(rf"[ \t]*\(?[ \t]*File\.expand_path\(\s*(?P<q>['\"])(?P<p>[^'\"#\n]*)(?P=q)\s*,\s*{_BASE}\s*\)")
_JOIN = re.compile(rf"[ \t]*\(?[ \t]*File\.join\(\s*{_BASE}\s*,(?P<parts>(?:\s*['\"][^'\"#\n]*['\"]\s*,?)+)\)")
_REF = re.compile(r"(?<![\w:@$])(?P<r>(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*)")
_CONST_GET = re.compile(r"(?:(?P<recv>(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*)[ \t]*\.[ \t]*)?\bconst_get[ \t]*\([ \t]*")
_CONSTANTIZE = re.compile(r"(?P<lit>\"[ \n]*\"|'[ \n]*')[ \t]*\.[ \t]*(?:safe_)?constantize(?![\w?!])")
_CONST_NAME = re.compile(r"(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*")
_CONST_DEF = re.compile(r"(?P<name>[A-Z]\w*)[ \t]*=(?![=~>])")
_MEMBER = re.compile(r"(?:def|attr_\w+|alias|alias_method|include|extend|prepend|[A-Z]\w*[ \t]*=(?![=~>]))(?![\w?!])")
# load path lines in a Gemfile, gemspec or Rakefile
_LOAD_PATH = re.compile(r"\$(?:LOAD_PATH|:)\s*(?:\.\s*(?:unshift|push|prepend|append|insert|<<)|<<)\s*\(?\s*(?:\d+\s*,\s*)?")
_REQUIRE_PATHS = re.compile(r"\.require_paths?\s*=\s*(?P<v>\[[^\]]*\]|%[wW][\[(]([^\])]*)[\])]|['\"][^'\"]*['\"])")
_DASH_I = re.compile(r"(?<![\w-])-I\s*(?P<p>[\w./-]+)")
_LIBS = re.compile(r"\.libs\s*(?:<<|\.push\(?|\+=\s*\[?)\s*(?P<q>['\"])(?P<p>[^'\"]+)(?P=q)")
MANIFESTS = ("Gemfile", "Rakefile", ".rspec")
MANIFEST_SUFFIXES = (".gemspec",)
_KW = frozenset(("if", "unless", "while", "until", "case", "when", "do", "end", "return", "and", "or",
                 "not", "then", "else", "elsif", "begin", "rescue", "ensure", "yield", "self", "nil",
                 "true", "false", "def", "class", "module", "super", "in"))


def _literal_arg(nc: str, at: int) -> tuple[str, str] | None:
    """(base, path) of the argument at `at`; base is "lib" (a load path), "dir" or "file"; None if dynamic."""
    m = _EXPAND.match(nc, at)
    if m:
        return ("file" if m.group("base") == "__FILE__" else "dir"), m.group("p")
    m = _JOIN.match(nc, at)
    if m:
        return "dir", posixpath.join(*re.findall(r"['\"]([^'\"]*)['\"]", m.group("parts")))
    m = _LIT.match(nc, at)
    if m and not (m.group("q") == '"' and "#{" in m.group("p")):
        return "lib", m.group("p")
    return None


def _from(path: str, base: str, rel: str) -> str:
    """rel against the file (File.expand_path(rel, __FILE__)) or its directory."""
    start = path if base == "file" else dir_of(path)
    return posixpath.join("" if start == "." else start, rel)


def _scopes(blocks, code: str):
    """(start, end, qualified name) of every class and module block (not class << self)."""
    out: list[tuple[int, int, str, int, bool]] = []
    stack: list[tuple[int, str]] = []
    for kw, at, _oe, close, _after in blocks:
        if kw not in ("class", "module") or _SINGLETON.match(code, at):
            continue
        m = _CLASS.match(code, at) if kw == "class" else _MODULE.match(code, at)
        if not m:
            continue
        while stack and stack[-1][0] <= at:
            stack.pop()
        outer = stack[-1][1] if stack else ""
        nm = m.group("name")
        q = nm[2:] if nm.startswith("::") else (f"{outer}::{nm}" if outer else nm)
        out.append((at, close, q, m.end("name"), kw == "class"))
        stack.append((close, q))
    return out


def _rb_file_facts(text: str):
    """(loads, declared constants, refs): loads are (keyword, base, path); refs (scopes, name)."""
    def compute():
        s = ruby_scan(text)
        code, nc = s.code, s.nc
        blocks = ruby_blocks(code)
        loads: list[tuple[str, str, str]] = []  # (keyword, base, path)
        for m in _LOADER.finditer(code):
            if re.search(r"\bdef\s+$", code[max(0, m.start() - 8):m.start()]):
                continue
            at = m.end()
            if m.group("kw") == "autoload":
                am = _AUTOLOAD_NAME.match(nc, at)
                if not am:
                    continue
                at = am.end()
            got = _literal_arg(nc, at)
            if got is not None:
                loads.append((m.group("kw"), *got))
        types = _scopes(blocks, code)
        strong: list[str] = []
        names_at: set[int] = set()
        for at, close, q, name_end, is_class in types:
            names_at.update(range(at, name_end))
            depth = s.depth_at(name_end) if name_end < len(code) else 0
            inner = [b for b in types if at < b[0] < close]
            member = is_class
            for k in line_starts(s, name_end, close, depth):
                if any(b[0] == k for b in inner):
                    continue
                cm = _CONST_DEF.match(code, k)
                if cm:
                    strong.append(f"{q}::{cm.group('name')}")
                if _MEMBER.match(code, k):
                    member = True
            if member:  # a module that only holds other types is a namespace, not a definition
                strong.append(q)
        for k in line_starts(s, 0, len(code), 0):
            cm = _CONST_DEF.match(code, k)
            if cm:
                strong.append(cm.group("name"))
        refs: list[tuple[tuple[str, ...], str]] = []
        for m in _REF.finditer(code):
            if m.start() in names_at:
                continue
            enclosing = tuple(q for at, close, q, _ne, _c in types if at < m.start() < close)
            scopes: list[str] = []
            for q in enclosing:
                parts = q.split("::")
                scopes += ["::".join(parts[:i]) for i in range(1, len(parts) + 1)]
            refs.append((tuple(dict.fromkeys(scopes)), m.group("r")))
        return tuple(loads), tuple(dict.fromkeys(strong)), tuple(dict.fromkeys(refs))
    from rco.core import memo
    from rco.store.facts import cached_facts
    return memo.cached("rb_facts", text, lambda: cached_facts("rb_facts", text, compute))


def _with_rb(p: str) -> str:
    return p if p.endswith(RUBY_EXT) else p + ".rb"


def _on_load_path(rel: str, here: str, f: RepoFacts) -> list[str]:
    """The files `require rel` finds: each load path that has it; the nearest to the requirer wins."""
    hits = []
    for lp in f.rb_load_paths:
        cand = _norm(posixpath.join("" if lp == "." else lp, _with_rb(rel)))
        if cand in f.paths:
            hits.append((lp, cand))
    if len(hits) <= 1:
        return [c for _lp, c in hits]
    best = max(_common_dirs(lp, here) for lp, _c in hits)
    return sorted(c for lp, c in hits if _common_dirs(lp, here) == best)


def _conventional(name: str, path: str) -> bool:
    """The file's path ends with the constant path (A::FooBar -> a/foo_bar.rb), case and _ aside."""
    want = [seg.lower() for seg in name.split("::")]
    have = [seg.replace("_", "").lower() for seg in path.rsplit(".", 1)[0].split("/")]
    return len(have) >= len(want) and have[-len(want):] == want


def _rb_const(name: str, f: RepoFacts, here: str) -> list[str]:
    hits = f.rb_consts.get(name, ())
    if len(hits) <= 1:
        return list(hits)
    conv = [h for h in hits if _conventional(name, h)]
    if conv:
        return conv
    best = max(_common_dirs(dir_of(c), here) for c in hits)
    return sorted(c for c in hits if _common_dirs(dir_of(c), here) == best)


def _resolve_ref(scopes: tuple[str, ...], ref: str, f: RepoFacts, here: str) -> list[str]:
    """Ruby's lexical lookup: innermost scope first, then the top level; the longest known prefix of ref."""
    parts = ref.lstrip(":").split("::")
    for sc in ([""] if ref.startswith("::") else [*reversed(scopes), ""]):
        for n in range(len(parts), 0, -1):
            hit = _rb_const("::".join(([sc] if sc else []) + parts[:n]), f, here)
            if hit:
                return hit
    return []


def _named_constants(text: str) -> list[str]:
    """Constant paths a file spells out: `const_get("Mod::Name")`, `Mod.const_get("Name")` (as Mod::Name) and
    `"Mod::Name".constantize` or `.safe_constantize`. Literal only: an interpolated, built or symbol name adds nothing."""
    s = ruby_scan(text)
    forbid = PLAIN + ("#{",)
    out: list[str] = []
    for m in _CONST_GET.finditer(s.code):
        lit = literal_arg(s, m.end(), "\"'", forbid)
        if lit and _CONST_NAME.fullmatch(lit):
            recv = (m.group("recv") or "").lstrip(":")
            out.append(f"{recv}::{lit.lstrip(':')}" if recv and recv != "Object" else lit.lstrip(":"))
    for m in _CONSTANTIZE.finditer(s.code):
        lit = s.nc[m.start("lit") + 1:m.end("lit") - 1]
        if _CONST_NAME.fullmatch(lit) and not any(x in lit for x in forbid):
            out.append(lit.lstrip(":"))
    return out


def _rb_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Libraries a Ruby file requires by name (the first segment: json, net, active_support) that
    no load path of the repo holds. The requires are the ones _rb_file_facts already read for the edges."""
    here = dir_of(path)
    out: set[str] = set()
    for kw, base, rel in _rb_file_facts(text)[0]:
        if (kw == "require" and base == "lib" and rel and not rel.startswith((".", "/"))
                and not _on_load_path(rel, here, f)):
            out.add(rel.split("/")[0].removesuffix(".rb"))
    return out


def _ruby(path: str, text: str, f: RepoFacts) -> set[str]:
    here = dir_of(path)
    hits: set[str] = set()
    loads, own, refs = _rb_file_facts(text)
    for kw, base, rel in loads:
        if base != "lib":
            for cand in (_norm(_from(path, base, rel)), _norm(_with_rb(_from(path, base, rel)))):
                if cand in f.paths:
                    hits.add(cand)
                    break
        elif kw == "require_relative":
            cand = _norm(_from(path, "dir", _with_rb(rel)))
            if cand in f.paths:
                hits.add(cand)
        elif kw == "load":
            for cand in (_norm(rel), _norm(_from(path, "dir", rel))):
                if cand in f.paths:
                    hits.add(cand)
                    break
            else:
                hits.update(_on_load_path(rel, here, f))
        else:  # require, autoload
            hits.update(_on_load_path(rel, here, f))
    if f.rb_consts:
        own_set = set(own)
        for scopes, ref in refs:
            if ref in own_set:
                continue
            hits.update(_resolve_ref(scopes, ref, f, here))
        if "const_get" in text or "constantize" in text:
            for name in _named_constants(text):
                if name not in own_set:
                    hits.update(_rb_const(name, f, here))
    return hits


def _gem_paths(d: str, text: str, name: str) -> list[str]:
    """Load path directories one Gemfile, gemspec or Rakefile names, relative to its folder."""
    out: list[str] = []
    rel: list[str] = []
    if name.endswith(".gemspec"):
        m = _REQUIRE_PATHS.search(text)
        rel += re.findall(r"[\w./-]+", m.group("v").replace("%w", "").replace("%W", "")) if m else ["lib"]
    for m in _LOAD_PATH.finditer(text):
        got = _literal_arg(text, m.end())
        if got is not None:
            base, p = got
            out.append(_from(posixpath.join("" if d == "." else d, name), base, p) if base != "lib"
                       else posixpath.join("" if d == "." else d, p))
    rel += [m.group("p") for m in _DASH_I.finditer(text)]
    rel += [m.group("p") for m in _LIBS.finditer(text)]
    out += [posixpath.join("" if d == "." else d, r) for r in rel]
    return out


class _RubyConstsReader(BaseReader):
    """Ruby constants declared by one .rb file, kept by blob id (card 1603)."""

    name = "ruby_consts"
    code = ("rco.lang.ruby.edges",)

    def build(self, path: str, data: bytes, **ctx) -> object:
        return sorted(_rb_file_facts(textio.decode_outside(data, strip_bom=True))[1])


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Load paths (lib/ and those the gem files name) and the constants each Ruby file declares."""
    rb = sorted(p for p in paths if p.endswith(RUBY_EXT))
    if not rb:
        return {}
    dirs: set[str] = {"lib"}
    for p in sorted(paths):
        name = p.rsplit("/", 1)[-1]
        if name in MANIFESTS or name.endswith(MANIFEST_SUFFIXES):
            d = dir_of(p)
            base = "" if d == "." else d
            dirs.update(posixpath.join(base, x) for x in ("lib", "spec", "test"))
            if p in sources:
                dirs.update(_gem_paths(d, textio.decode_outside(sources[p], strip_bom=True), name))
    have = {dir_of(p) for p in rb}
    roots: set[str] = set()
    for d in dirs:
        nd = _norm(d)
        if nd is not None and any(h == nd or h.startswith(nd + "/") or nd == "." for h in have):
            roots.add(nd)
    consts: dict[str, list[str]] = {}
    rb_in = [p for p in rb if p in sources]
    if isinstance(sources, Sources):
        rb_consts = sources.reader.like(_RubyConstsReader).get(sources, rb_in) if rb_in else {}
    else:
        rb_consts = {p: sorted(_rb_file_facts(textio.decode_outside(sources[p], strip_bom=True))[1]) for p in rb_in}
    for p in rb_in:
        for q in rb_consts[p]:
            consts.setdefault(q, []).append(p)
    return {"rb_load_paths": tuple(sorted(roots)), "rb_consts": {k: tuple(v) for k, v in consts.items()}}


def calls(body: str) -> set[str]:
    """Method names a body calls: name( , .name and a bare name that starts a statement."""
    got = set(re.findall(r"(?:\.|^|[\s(;=!&|,{])([a-z_]\w*[?!]?)(?=[\s(.,;)}]|$)", body, re.M))
    return got - _KW
