"""Two-way docs <-> code consistency across trees and forest (`rco map --doc-sync`).

Checks both directions deterministically with zero duplicate blob reads:
- Docs -> Code:
  - Trees: dead CLI subcommand/flag mentions (including flags after positional args) and dead
    qualified Python symbol references (`pkg.mod.Sym`, `module.func()`, `ClassName.method`).
  - Forest: dead repo file/directory paths and dead dotted module references in Markdown docs.
- Code -> Docs:
  - Trees: undocumented public commands, flags, routes, exports, and code modules whose
    public contracts have no doc link, each paired with a `suggested_doc`.
  - Forest: undocumented code subsystems/modules and undocumented entrypoints, each paired
    with a `suggested_doc`.

Supports `--diff [BASE]` for branch-scoped PR checks and `--strict` for exit code 1 on
actionable findings. Default output is compact Markdown (for an agent to ingest whole);
`--format json` emits the structured `rco.docsync/1` object for programmatic slicing.
"""
from __future__ import annotations

import fnmatch
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from rco.core import gitread, textio
from rco.core.doclinks import (
    Contract,
    Index,
    Link,
    Mention,
    Span,
    _FENCE,
    _LINKED_KINDS,
    _ROOT_SKIP,
    _SUBWORD,
    _TICK,
    _fixture,
    _public,
    _sections_all,
    _word,
    contracts_of_map,
    doc_files,
    doc_mentions,
    flag_mentions,
    is_doc_path,
    is_flag_text_path,
    modules_of_map,
    norm,
    spans_by_contract,
)
from rco.core.output import UsageError
from rco.registry import lang_of

__all__ = ["DiffScope", "DocSyncReport", "doc_sync", "run_doc_sync"]

_CODE_NODE_KINDS = frozenset({
    "pymodule", "srcmodule", "command", "route", "table", "class", "function", "export",
})
_SKIP_FOREST_PARTS = frozenset({
    "test", "tests", "fixture", "fixtures", "testdata", "docs", "doc",
})
_DOTTED_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
_QUAL_SYM_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])([A-Za-z_][A-Za-z0-9_]*(?:(?:\.|::|#)[A-Za-z_][A-Za-z0-9_]*)+)(\(\))?(?![A-Za-z0-9_./-])"
)
_MEMBER_SEP_RE = re.compile(r"::|#")  # Foo::bar (C++, Rust, PHP, Ruby) and Foo#bar (Ruby, Javadoc)
_SHELL_SEP_RE = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
_PLACEHOLDER_CHARS = frozenset("*?<>{}$")
_FILE_EXTS = frozenset({
    "md", "markdown", "json", "toml", "yml", "yaml", "txt", "db", "lock", "cfg", "ini",
    "csv", "html", "xml", "env", "log", "sock", "map", "forest", "out", "in", "bak",
    "tmp", "whl", "gz", "zip", "sh", "py", "js", "ts", "tsx", "jsx", "css", "sql",
    "svg", "png", "jpg", "jpeg", "gif", "pdf", "rst", "tex",
})
_SHELL_FENCES = frozenset({
    "", "sh", "bash", "shell", "zsh", "fish", "console", "terminal",
})
_GENERIC_FLAGS = frozenset({
    "--flag", "--flags", "--option", "--options", "--arg", "--args", "--param", "--key",
    "--value", "--foo", "--bar", "--baz", "--xyz", "--...",
})
_STDLIB_NAMES = frozenset(getattr(sys, "stdlib_module_names", ()))
_GENERIC_VAR_NAMES = frozenset({
    "self", "cls", "app", "db", "res", "req", "obj", "data", "cfg", "config", "test", "tests",
    "client", "server", "file", "dir", "item", "row", "node", "tree", "map", "list", "dict",
    "set", "str", "int", "float", "bool", "bytes", "io", "url", "http", "time", "date", "log",
    "git", "cli", "cmd", "env", "opt", "arg", "args", "err", "out", "src", "pkg", "mod",
    "foo", "bar", "baz", "example", "sample", "user", "repo", "path", "root", "ctx", "session",
    "conn", "cursor", "store", "cache", "index", "report", "result", "state", "event", "msg",
    "proc", "sub", "buf", "stream", "reader", "writer", "handler", "runner", "worker", "task",
})
_COMMON_OBJECT_ATTRS = frozenset({
    "keys", "values", "items", "get", "pop", "update", "copy", "clear", "setdefault",
    "append", "extend", "insert", "remove", "sort", "reverse", "count", "index",
    "add", "discard", "union", "intersection", "difference",
    "read", "write", "close", "flush", "seek", "tell", "open",
    "encode", "decode", "strip", "split", "join", "replace", "format", "startswith", "endswith",
    "name", "value", "args", "kwargs", "type", "kind", "id", "path", "data",
    "from_dict", "to_dict", "model_dump", "model_validate", "asdict", "astuple",
})
_ALL_CAPS_RE = re.compile(r"^[A-Z][A-Z0-9_-]*$")
_WELL_KNOWN_CAPS_STEMS = frozenset({
    "README", "LICENSE", "CHANGELOG", "CONTRIBUTING", "SECURITY", "BUILD", "SKILL",
    "AUTHORS", "NOTICE", "PATENTS", "Makefile", "Dockerfile", "AGENTS", "CLAUDE",
})


def _ignored(path: str, globs: Sequence[str]) -> bool:
    """True when path matches any glob (supports trailing /** for directory prefixes)."""
    if not globs:
        return False
    norm_p = path.strip("/")
    for g in globs:
        glob_expr = g.strip("/")
        if not glob_expr:
            continue
        if glob_expr.endswith("/**"):
            prefix = glob_expr[:-3]
            if norm_p == prefix or norm_p.startswith(prefix + "/"):
                return True
        if fnmatch.fnmatch(norm_p, glob_expr):
            return True
    return False


def _repo_dirs(repo_paths: Iterable[str]) -> tuple[set[str], set[str]]:
    """(all directory prefixes, non-hidden top-level directory names) for tracked repo_paths."""
    dirs: set[str] = set()
    tops: set[str] = set()
    for p in repo_paths:
        parts = p.split("/")
        if len(parts) > 1:
            if not parts[0].startswith("."):
                tops.add(parts[0])
            for i in range(1, len(parts)):
                dirs.add("/".join(parts[:i]))
    return dirs, tops


def _is_code_forest_module(entry: Mapping, tree: Mapping | None,
                           ignore: Sequence[str]) -> bool:
    """True when entry is a non-test, non-doc, non-ignored forest module with code nodes."""
    mid = entry.get("id", "")
    if not mid or mid == ".":
        return False
    parts = mid.split("/")
    if any(p.startswith(".") for p in parts):
        return False
    if any(p.lower() in _SKIP_FOREST_PARTS for p in parts):
        return False
    if _ignored(mid, ignore):
        return False
    if tree is None:
        return False
    return any(n.get("kind") in _CODE_NODE_KINDS for n in tree.get("nodes") or ())


def _pkg_rel_paths(paths: Iterable[str]) -> set[str]:
    """Package-relative suffixes for paths under src/<pkg>/... or lib/<pkg>/..."""
    out: set[str] = set()
    for p in paths:
        parts = p.split("/")
        if len(parts) >= 4 and parts[0] in ("src", "lib"):
            out.add("/".join(parts[2:]))
    return out


# ------------------------------------------------------------ Markdown chunk scanning

@dataclass(frozen=True)
class _Chunk:
    path: str
    span: Span
    text: str
    fenced: bool
    fence_lang: str


def _scan_markdown_chunks(files: Mapping[str, bytes],
                          ignore: Sequence[str]) -> list[_Chunk]:
    """Extract inline backtick spans and fenced code blocks from non-ignored Markdown files.

    Cached in the facts store when `files` is a Sources mapping (zero duplicate blob reads).
    """
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    if isinstance(files, Sources):
        got = files.reader.like(DocReader).cached(
            "markdown_chunks",
            [files.key(), list(ignore)],
            lambda: [
                [c.path, c.span.start, c.span.end, c.text, c.fenced, c.fence_lang]
                for c in _scan_markdown_chunks_uncached(files, ignore)
            ],
            code=(__name__,),
        )
        return [_Chunk(p, Span(p, s, e), t, f, lang) for p, s, e, t, f, lang in got]
    return _scan_markdown_chunks_uncached(files, ignore)


def _scan_markdown_chunks_uncached(files: Mapping[str, bytes],
                                   ignore: Sequence[str]) -> list[_Chunk]:
    out: list[_Chunk] = []
    for path in sorted(files):
        if not is_doc_path(path) or _ignored(path, ignore):
            continue
        text = textio.decode_outside(files[path])
        lines = text.split("\n")
        i = 0
        while i < len(lines):
            fm = _FENCE.match(lines[i])
            if fm:
                fence_ch = fm.group(1)[0]
                fence_len = len(fm.group(1))
                lang = (fm.group(2) or "").strip().lower()
                start = i + 1
                body: list[str] = []
                i += 1
                while i < len(lines):
                    end_m = _FENCE.match(lines[i])
                    if end_m and end_m.group(1)[0] == fence_ch and len(end_m.group(1)) >= fence_len:
                        i += 1
                        break
                    body.append(lines[i])
                    i += 1
                end = i
                if body:
                    out.append(_Chunk(path, Span(path, start, end), "\n".join(body), True, lang))
                continue
            ln = lines[i]
            if "`" in ln:
                for tm in _TICK.finditer(ln):
                    chunk_text = tm.group(2).strip()
                    if chunk_text:
                        out.append(_Chunk(path, Span(path, i + 1, i + 1), chunk_text, False, ""))
            i += 1
    return out


# ------------------------------------------------------------ Docs -> Code: CLI commands & flags

def _has_placeholder(tok: str) -> bool:
    return any(ch in tok for ch in _PLACEHOLDER_CHARS) or "..." in tok


def _strip_optional(tok: str) -> tuple[str, bool]:
    """Drop surrounding `[...]` optional syntax; return (inner, was_optional)."""
    if len(tok) >= 2 and tok.startswith("[") and tok.endswith("]"):
        return tok[1:-1], True
    if tok.startswith("["):
        return tok[1:], True
    if tok.endswith("]"):
        return tok[:-1], True
    return tok, False


def _owned_flags(ix: Index, cmd: tuple[str, ...]) -> set[str]:
    """All normalized flags owned by `cmd` or any ancestor prefix of `cmd`."""
    return {
        norm(c.name)
        for cs in ix.flags.values()
        for c in cs
        if tuple(_word(w) for w in c.qn.split()[:-1]) == cmd[:len(c.qn.split()) - 1]
    }


def _dead_cli_refs(chunks: Sequence[_Chunk], ix: Index) -> list[tuple[str, str, Span]]:
    """(name, command, span) for dead CLI subcommands and flags in Markdown docs.

    Checks inline backticks and shell/unspecified code fences only (skips JSON/YAML/Markdown
    fences). Checks flags anywhere in the same command segment, including after positional args
    or other flags, while ignoring angle-bracket placeholders (`<cmd>`) and ellipsis (`...`).
    """
    if not ix.commands:
        return []
    roots_with_subs = {
        k[0] for k in ix.commands
        if len(k) == 1 and any(len(o) > 1 and o[0] == k[0] for o in ix.commands)
    }
    all_roots = {k[0] for k in ix.commands}
    exact_roots = {c.qn.split()[0] for cs in ix.commands.values() for c in cs if c.qn}
    owned_cache: dict[tuple[str, ...], set[str]] = {}
    out: list[tuple[str, str, Span]] = []

    for ch in chunks:
        if ch.fenced and ch.fence_lang not in _SHELL_FENCES:
            continue
        lines = ch.text.split("\n") if ch.fenced else [ch.text]
        for line_off, raw_line in enumerate(lines):
            line = raw_line.strip().replace("\\|", " | ")
            if not line or line.startswith("#"):
                continue
            if ch.fenced and " #" in line:
                line = line.split(" #", 1)[0].rstrip()
            if line.startswith("$ "):
                line = line[2:].strip()
            span = (Span(ch.path, ch.span.start + line_off + 1, ch.span.start + line_off + 1)
                    if ch.fenced else ch.span)
            for seg in _SHELL_SEP_RE.split(line):
                seg = seg.strip()
                if not seg:
                    continue
                raw_toks = seg.split()
                if not raw_toks:
                    continue
                first_raw = raw_toks[0].strip("`'\"")
                first = _word(first_raw)
                if first not in all_roots or (exact_roots and first_raw not in exact_roots):
                    continue

                cmd: tuple[str, ...] = (first,)
                idx = 1
                omitted_sub = False
                unknown_sub = False
                while idx < len(raw_toks):
                    t_raw = raw_toks[idx].strip("`'\",;:")
                    t_clean, was_opt = _strip_optional(t_raw)
                    if not t_clean:
                        idx += 1
                        continue
                    if t_clean == "..." or (t_clean.startswith("<") and t_clean.endswith(">")):
                        if len(cmd) == 1 and first in roots_with_subs:
                            omitted_sub = True
                        break
                    if t_clean.startswith("-"):
                        break
                    if _has_placeholder(t_clean) or "/" in t_clean or "." in t_clean:
                        break
                    cand = cmd + (_word(t_clean),)
                    if cand in ix.commands:
                        cmd = cand
                        idx += 1
                        continue
                    if (len(cmd) == 1 and first in roots_with_subs
                            and not was_opt and _SUBWORD.match(t_clean)):
                        out.append((t_clean, first, span))
                        unknown_sub = True
                    break

                if omitted_sub or unknown_sub:
                    continue
                if cmd not in ix.commands:
                    continue

                owned = owned_cache.get(cmd)
                if owned is None:
                    owned = _owned_flags(ix, cmd)
                    owned_cache[cmd] = owned
                if not owned:
                    continue

                for t_raw in raw_toks[idx:]:
                    t_raw = t_raw.strip("`'\",;:")
                    if t_raw == "--":
                        break
                    t_clean, _ = _strip_optional(t_raw)
                    if not t_clean.startswith("--"):
                        if t_clean == "..." or (t_clean.startswith("<") and t_clean.endswith(">")):
                            if len(cmd) == 1 and first in roots_with_subs:
                                break
                        continue
                    if _has_placeholder(t_clean):
                        continue
                    # Handle slash-separated flag shorthands like --eta/--started/--progress
                    candidates = t_clean.split("/") if "/--" in t_clean else [t_clean]
                    for part in candidates:
                        if not part.startswith("--") or _has_placeholder(part):
                            continue
                        flag = part.split("=", 1)[0].rstrip(".,;:)]}\\")
                        if len(flag) <= 2 or flag.endswith("-"):
                            continue
                        key = norm(flag)
                        if key in _ROOT_SKIP or flag.lower() in _GENERIC_FLAGS:
                            continue
                        if key not in owned:
                            out.append((flag, " ".join(cmd), span))

    return sorted(set(out), key=lambda d: (d[2], d[0], d[1]))


# ------------------------------------------------------------ Docs -> Code: Python symbols

@dataclass(frozen=True)
class _SymbolTable:
    mod_symbols: dict[str, set[str]]
    mod_submodules: dict[str, set[str]]
    mod_leaf_map: dict[str, list[str]]
    class_members: dict[str, set[str]]
    class_counts: dict[str, int]
    class_bases: dict[str, set[str]]
    mod_to_path: dict[str, str]


def _build_symbol_table(map_obj: Mapping, mod_map: Mapping[str, str]) -> _SymbolTable:
    """Build module and class symbol tables from map_obj (zero extra blob reads)."""
    mod_symbols: dict[str, set[str]] = {}
    mod_submodules: dict[str, set[str]] = {}
    mod_leaf_map: dict[str, list[str]] = {}
    class_members: dict[str, set[str]] = {}
    class_counts: dict[str, int] = {}
    class_bases: dict[str, set[str]] = {}
    mod_to_path: dict[str, str] = {}

    for path, mn in mod_map.items():
        if not mn:
            continue
        mod_symbols.setdefault(mn, set())
        mod_to_path[mn] = path
        if not _fixture(path):
            leaf = mn.rsplit(".", 1)[-1]
            mod_leaf_map.setdefault(leaf, []).append(mn)
        parts = mn.split(".")
        for i in range(1, len(parts)):
            parent = ".".join(parts[:i])
            mod_submodules.setdefault(parent, set()).add(parts[i])

    def walk(nodes: Iterable[Mapping], file_path: str, cur_class: str) -> None:
        mn = mod_map.get(file_path, "")
        is_test = _fixture(file_path)
        for n in nodes:
            here = n.get("path") or file_path
            mn_here = mod_map.get(here, mn)
            kind = n.get("kind", "")
            name = n.get("name", "")
            if mn_here and name and kind in ("function", "class", "constant", "export", "field"):
                mod_symbols.setdefault(mn_here, set()).add(name)
            if kind == "class" and name:
                if not is_test:
                    class_counts[name] = class_counts.get(name, 0) + 1
                    class_members.setdefault(name, set())
                    sig = n.get("signature", "") or ""
                    if "(" in sig and ")" in sig:
                        inside = sig.split("(", 1)[1].rsplit(")", 1)[0]
                        bases = {b.strip().split("[", 1)[0].rsplit(".", 1)[-1]
                                 for b in inside.split(",") if b.strip()}
                        class_bases.setdefault(name, set()).update(bases)
                walk(n.get("children") or (), here, name)
                continue
            if cur_class and name and kind in ("method", "function", "field", "constant"):
                if mn_here:
                    mod_symbols.setdefault(mn_here, set()).add(f"{cur_class}.{name}")
                if not is_test:
                    class_members.setdefault(cur_class, set()).add(name)
            walk(n.get("children") or (), here, cur_class)

    for t in map_obj.get("trees") or ():
        walk(t.get("nodes") or (), "", "")

    return _SymbolTable(
        mod_symbols=mod_symbols,
        mod_submodules=mod_submodules,
        mod_leaf_map=mod_leaf_map,
        class_members=class_members,
        class_counts=class_counts,
        class_bases=class_bases,
        mod_to_path=mod_to_path,
    )


def _in_package_submodules(pkg: str, sym: str, sym_table: _SymbolTable) -> bool:
    """True when `sym` is defined in any submodule under package `pkg` (re-export guard)."""
    prefix = pkg + "."
    for mn, syms in sym_table.mod_symbols.items():
        if mn.startswith(prefix) and sym in syms:
            return True
    return False


def _class_has_member(cls: str, member: str, sym_table: _SymbolTable,
                      seen: set[str] | None = None) -> bool:
    if member in sym_table.class_members.get(cls, ()):
        return True
    if seen is None:
        seen = set()
    if cls in seen:
        return False
    seen.add(cls)
    for base in sym_table.class_bases.get(cls, ()):
        if base in sym_table.class_members:
            if _class_has_member(base, member, sym_table, seen):
                return True
        elif base not in ("object", "Protocol", "Generic"):
            return True
    return False


def _dead_member_ref(raw: str, called: bool, sym_table: _SymbolTable) -> tuple[str, str] | None:
    """(reference as written, class) when `Class::member` or `Class#member` names a member that
    the one class of that name does not have. Only the last two names are read, so
    `ns::Class::member` is checked like `Class::member`."""
    parts = [p for p in _MEMBER_SEP_RE.split(raw) if p]
    if "." in raw or len(parts) < 2:
        return None
    head, member = parts[-2:]
    if not (head[0].isupper() and any(c.islower() for c in head)) or head.lower() in _GENERIC_VAR_NAMES:
        return None
    if sym_table.class_counts.get(head) != 1 or member.startswith("_"):
        return None
    if (member in _COMMON_OBJECT_ATTRS or member in sym_table.class_counts
            or _class_has_member(head, member, sym_table)):
        return None
    return raw + ("()" if called else ""), head


def _dead_symbol_refs(chunks: Sequence[_Chunk], sym_table: _SymbolTable,
                      known_modules: set[str], pkg_prefixes: set[str],
                      pkg_roots: set[str]) -> list[tuple[str, str, Span]]:
    """(symbol, owner, span) for dead qualified symbol references in inline backticks.

    Checks `pkg.mod.symbol`, `pkg.mod.Class.method`, `module.func()`, and `ClassName.method`
    (Python), and `Class::member` and `Class#member` (any language), only in inline Markdown
    backticks (never code fences) to maintain high precision.
    """
    out: list[tuple[str, str, Span]] = []
    for ch in chunks:
        if ch.fenced:
            continue
        if "://" in ch.text or "/" in ch.text or _has_placeholder(ch.text):
            continue
        for m in _QUAL_SYM_RE.finditer(ch.text):
            raw = m.group(1)
            called = bool(m.group(2))
            if _MEMBER_SEP_RE.search(raw):
                dead = _dead_member_ref(raw, called, sym_table)
                if dead:
                    out.append((dead[0], dead[1], ch.span))
                continue
            parts = raw.split(".")
            ext = parts[-1].lower()
            if ext in _FILE_EXTS or bool(lang_of(f"x.{ext}")):
                continue
            if raw in known_modules or raw in pkg_prefixes:
                continue
            leaf = parts[-1]
            if leaf.startswith("_"):
                continue

            if parts[0] in pkg_roots:
                parent = ".".join(parts[:-1])
                if parent in known_modules:
                    if leaf in sym_table.mod_submodules.get(parent, ()):
                        continue
                    if leaf in sym_table.mod_symbols.get(parent, ()):
                        continue
                    if parent in pkg_prefixes and _in_package_submodules(parent, leaf, sym_table):
                        continue
                    if leaf in _STDLIB_NAMES:
                        continue
                    out.append((raw + ("()" if called else ""), parent, ch.span))
                    continue
                if len(parts) >= 3:
                    grandparent = ".".join(parts[:-2])
                    cls_name = parts[-2]
                    if grandparent in known_modules and cls_name in sym_table.mod_symbols.get(grandparent, ()):
                        if (f"{cls_name}.{leaf}" in sym_table.mod_symbols.get(grandparent, ())
                                or leaf in _COMMON_OBJECT_ATTRS
                                or _class_has_member(cls_name, leaf, sym_table)):
                            continue
                        out.append((raw + ("()" if called else ""), f"{grandparent}.{cls_name}", ch.span))
                        continue
                continue

            if len(parts) == 2:
                head, member = parts
                if (head[0].isupper() and any(c.islower() for c in head)
                        and sym_table.class_counts.get(head) == 1
                        and head.lower() not in _GENERIC_VAR_NAMES):
                    if member in _COMMON_OBJECT_ATTRS or _class_has_member(head, member, sym_table):
                        continue
                    out.append((raw + ("()" if called else ""), head, ch.span))
                    continue
                if (called and len(head) >= 4 and head.islower()
                        and head not in _STDLIB_NAMES and head not in _GENERIC_VAR_NAMES):
                    mods = sym_table.mod_leaf_map.get(head, [])
                    if len(mods) == 1 and mods[0] not in pkg_prefixes:
                        full_mod = mods[0]
                        if (member not in sym_table.mod_symbols.get(full_mod, ())
                                and member not in sym_table.mod_submodules.get(full_mod, ())):
                            out.append((raw + "()", full_mod, ch.span))

    return sorted(set(out), key=lambda d: (d[2], d[0], d[1]))


# ------------------------------------------------------------ Docs -> Code: Forest paths & modules

def _is_placeholder_path(clean: str) -> bool:
    """True for path tokens that are clearly truncated globs or placeholder templates."""
    if clean.endswith(("-", "_")):
        return True
    last = clean.rsplit("/", 1)[-1]
    if "." in last:
        stem, ext = last.rsplit(".", 1)
        if ext.lower() != "md" and _ALL_CAPS_RE.match(stem) and stem not in _WELL_KNOWN_CAPS_STEMS:
            return True
    return False


def _truncated_path_spans(chunks: Sequence[_Chunk]) -> set[tuple[str, int, str]]:
    """(path, line, prefix) for path tokens immediately followed by glob/placeholder syntax in raw text."""
    bad: set[tuple[str, int, str]] = set()
    rx = re.compile(r"([A-Za-z_][\w./-]*)[*?<>{}$]")
    for ch in chunks:
        if ch.fenced:
            continue
        for m in rx.finditer(ch.text):
            pref = m.group(1).lstrip("./").rstrip("/")
            if "/" in pref:
                bad.add((ch.path, ch.span.start, pref))
    return bad


def _dead_forest_refs(mentions: Iterable[Mention], repo_paths: set[str],
                      repo_dirs: set[str], top_dirs: set[str],
                      forest_ids: set[str], known_modules: set[str],
                      pkg_prefixes: set[str], pkg_roots: set[str],
                      ix: Index,
                      truncated_paths: set[tuple[str, int, str]] | None = None
                      ) -> list[tuple[str, str, Span]]:
    """(kind, name, span) for Markdown mentions of repo paths or dotted modules that do not exist."""
    pkg_rel = _pkg_rel_paths(repo_paths) | _pkg_rel_paths(repo_dirs)
    trunc = truncated_paths or set()
    out: list[tuple[str, str, Span]] = []
    for m in mentions:
        if not is_doc_path(m.span.path):
            continue
        raw = m.raw.strip()
        if not raw or raw.startswith("-") or "://" in raw or raw.startswith("mailto:"):
            continue
        if any(ch in raw for ch in _PLACEHOLDER_CHARS) or "..." in raw:
            continue
        if "/" in raw:
            if m.fenced or raw.startswith("/"):
                continue
            clean = raw[2:] if raw.startswith("./") else raw
            clean = clean.rstrip("/")
            if not clean or "/" not in clean:
                continue
            if _is_placeholder_path(clean) or (m.span.path, m.span.start, clean) in trunc:
                continue
            head = clean.split("/", 1)[0]
            if head not in top_dirs:
                continue
            if (clean in repo_paths or clean in repo_dirs
                    or clean in forest_ids or clean in pkg_rel):
                continue
            out.append(("path", clean, m.span))
            continue
        if "." in raw and _DOTTED_RE.match(raw):
            parts = raw.split(".")
            if parts[0] not in pkg_roots:
                continue
            ext = parts[-1].lower()
            if ext in _FILE_EXTS or bool(lang_of(f"x.{ext}")):
                continue
            if raw in known_modules or raw in pkg_prefixes or raw in ix.qualified:
                continue
            parent = raw.rsplit(".", 1)[0]
            if parent in pkg_prefixes:
                out.append(("module", raw, m.span))
    return sorted(set(out), key=lambda d: (d[2], d[0], d[1]))


# ------------------------------------------------------------ Code -> Docs: Forest & Doc Suggester

def _module_doc_forms(mid: str, mod_names: Iterable[str]) -> set[str]:
    """Exact and package-relative names by which a Markdown doc can refer to forest module mid."""
    forms: set[str] = {mid}
    stripped = mid
    for prefix in ("src/", "lib/"):
        if mid.startswith(prefix) and len(mid) > len(prefix):
            stripped = mid[len(prefix):]
            forms.add(stripped)
            break
    if "/" in stripped:
        forms.add(stripped.replace("/", "."))
    for mn in mod_names:
        if mn:
            forms.add(mn)
    return forms


def _documented_forest_modules(code_entries: Sequence[Mapping],
                               trees_by_mod: Mapping[str, Mapping],
                               md_mentions: Sequence[Mention],
                               linked_paths: set[str],
                               mod_map: Mapping[str, str]) -> set[str]:
    """Forest module ids that at least one non-ignored Markdown doc mentions or links."""
    raw_tokens: set[str] = set()
    slash_dirs: set[str] = set()
    for m in md_mentions:
        if not is_doc_path(m.span.path):
            continue
        tok = m.raw.strip()
        if not tok:
            continue
        if tok.startswith("./"):
            tok = tok[2:]
        if tok.endswith("/"):
            slash_dirs.add(tok.rstrip("/"))
        clean = tok.rstrip("/")
        if clean:
            raw_tokens.add(clean)
            if "/" in clean:
                slash_dirs.add(clean.split("/", 1)[0])

    leaf_counts: dict[str, int] = {}
    for e in code_entries:
        leaf = e["id"].rsplit("/", 1)[-1]
        leaf_counts[leaf] = leaf_counts.get(leaf, 0) + 1

    documented: set[str] = set()
    for e in code_entries:
        mid = e["id"]
        tree = trees_by_mod.get(mid, {})
        tree_paths = {n.get("path", "") for n in tree.get("nodes") or () if n.get("path")}
        if tree_paths & linked_paths:
            documented.add(mid)
            continue
        mod_names = {mod_map[p] for p in tree_paths if p in mod_map}
        forms = _module_doc_forms(mid, mod_names)
        leaf = mid.rsplit("/", 1)[-1]
        hit = False
        for tok in raw_tokens:
            if tok in forms:
                hit = True
                break
            if any(tok.startswith(f + "/") or tok.startswith(f + ".") for f in forms):
                hit = True
                break
        if not hit and leaf_counts.get(leaf) == 1 and leaf in slash_dirs:
            hit = True
        if hit:
            documented.add(mid)
    return documented


def _documented_entrypoints(code_entries: Sequence[Mapping],
                            md_mentions: Sequence[Mention],
                            linked_commands: set[str]) -> list[tuple[str, str]]:
    """(module_id, entry_point) for code-forest entrypoints not mentioned in any Markdown doc."""
    md_raw: set[str] = set()
    md_norm: set[str] = set()
    for m in md_mentions:
        if not is_doc_path(m.span.path):
            continue
        raw = m.raw.strip()
        if raw:
            md_raw.add(raw)
            md_raw.add(raw.rsplit("/", 1)[-1])
            md_norm.add(norm(raw))
            md_norm.add(norm(raw.rsplit("/", 1)[-1]))
    linked_norm = ({norm(c.split()[0]) for c in linked_commands if c}
                   | {norm(c) for c in linked_commands})

    missing: list[tuple[str, str]] = []
    for e in code_entries:
        mid = e["id"]
        eps = e.get("entry_points") or ()
        owns_cmds = set(e.get("owns", {}).get("commands") or ())
        for ep in eps:
            if ep == "__main__":
                if any(c in linked_commands for c in owns_cmds):
                    continue
            base = ep.rsplit("/", 1)[-1]
            if ep in md_raw or base in md_raw or norm(ep) in md_norm or norm(base) in md_norm:
                continue
            if norm(ep) in linked_norm or norm(base) in linked_norm:
                continue
            missing.append((mid, ep))
    return sorted(set(missing))


class _DocSuggester:
    """Pick the best existing doc file to update for a Code -> Docs finding."""

    def __init__(self, md_links: Sequence[Link], doc_paths: Sequence[str],
                 path_to_mod: Mapping[str, str]) -> None:
        self.doc_paths = tuple(doc_paths)
        self.doc_set = set(doc_paths)
        self.path_to_mod = path_to_mod
        self.by_file: dict[str, Counter[str]] = {}
        self.by_mod: dict[str, Counter[str]] = {}
        self.by_kind: dict[str, Counter[str]] = {}

        for ln in md_links:
            dp = ln.mention.span.path
            cp = ln.contract.path
            self.by_file.setdefault(cp, Counter())[dp] += 1
            mid = path_to_mod.get(cp, "")
            if mid:
                self.by_mod.setdefault(mid, Counter())[dp] += 1
            k = "cli" if ln.contract.kind in ("command", "flag") else ln.contract.kind
            self.by_kind.setdefault(k, Counter())[dp] += 1

    @staticmethod
    def _pick(counts: Counter[str]) -> str | None:
        if not counts:
            return None
        return min(counts.items(), key=lambda kv: (-kv[1], kv[0].count("/"), kv[0]))[0]

    def suggest(self, code_path: str = "", kind: str = "", module_id: str = "") -> str | None:
        if not self.doc_paths:
            return None
        if code_path and code_path in self.by_file:
            got = self._pick(self.by_file[code_path])
            if got:
                return got
        mid = module_id or self.path_to_mod.get(code_path, "")
        if mid and mid in self.by_mod:
            got = self._pick(self.by_mod[mid])
            if got:
                return got
        k = "cli" if kind in ("command", "flag") else kind
        if k in ("cli", "route") and k in self.by_kind:
            got = self._pick(self.by_kind[k])
            if got:
                return got
        anchor = code_path or mid
        if anchor:
            parts = anchor.split("/")
            start = len(parts) - 1 if ("." in parts[-1] and code_path) else len(parts)
            for i in range(start, 0, -1):
                cand = "/".join(parts[:i]) + "/README.md"
                if cand in self.doc_set:
                    return cand
            area = (mid.rsplit("/", 1)[-1] if mid else parts[-1].rsplit(".", 1)[0]).lower()
            for cand in (f"docs/{area}.md", f"docs/{area}/README.md"):
                if cand in self.doc_set:
                    return cand
        if kind == "forest" and "docs/architecture.md" in self.doc_set:
            return "docs/architecture.md"
        if "README.md" in self.doc_set:
            return "README.md"
        return min(self.doc_paths, key=lambda p: (p.count("/"), p))


# ------------------------------------------------------------ Diff scoping (`--diff [BASE]`)

@dataclass(frozen=True)
class DiffScope:
    base: str
    head: str
    changed_paths: frozenset[str]
    deleted_paths: frozenset[str]
    added_lines: dict[str, frozenset[int]]
    removed_text: dict[str, tuple[str, ...]]
    base_paths: frozenset[str]


def _resolve_diff_base(repo: Path, head_sha: str, diff_arg: str) -> str:
    """Resolve the BASE commit for `--diff [BASE]`."""
    if diff_arg:
        try:
            return gitread.resolve(repo, diff_arg)
        except Exception as e:
            raise UsageError(f"--diff {diff_arg!r}: {e}") from None
    try:
        default_br = gitread.default_branch(repo)
    except Exception:
        default_br = ""
    if default_br and gitread.has_commit(repo, default_br):
        def_sha = gitread.resolve(repo, default_br)
        mb = gitread.merge_base(repo, def_sha, head_sha)
        if mb and mb != head_sha:
            return mb
    if gitread.has_commit(repo, f"{head_sha}~1"):
        return gitread.resolve(repo, f"{head_sha}~1")
    return head_sha


def _build_diff_scope(repo: Path, base_sha: str, head_sha: str,
                      head_paths: set[str]) -> DiffScope:
    """Build DiffScope using only git diff metadata and ls-tree (zero blob reads)."""
    if base_sha == head_sha:
        return DiffScope(base_sha, head_sha, frozenset(), frozenset(), {}, {}, frozenset(head_paths))
    base_ents = [e for e in gitread.ls_tree(repo, base_sha)
                 if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    base_paths = frozenset(e.path for e in base_ents)
    deleted = base_paths - head_paths
    dl = gitread.diff_lines(repo, base_sha, head_sha)
    changed = frozenset(dl.keys()) | deleted
    added_lines = {p: frozenset(a) for p, (a, _) in dl.items() if a}
    removed_text = {p: tuple(t for _, t in r) for p, (_, r) in dl.items() if r}
    return DiffScope(base_sha, head_sha, changed, deleted, added_lines, removed_text, base_paths)


def _span_in_added(span: Span, scope: DiffScope) -> bool:
    lines = scope.added_lines.get(span.path)
    if not lines:
        return False
    return any(span.start <= ln <= span.end for ln in lines)


def _token_in_removed_code(token: str, scope: DiffScope, *, quoted: bool = False) -> bool:
    if not token:
        return False
    if quoted:
        pat = re.compile(r"['\"]" + re.escape(token) + r"['\"]")
    else:
        pat = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(token) + r"(?![A-Za-z0-9_-])")
    for p, lines in scope.removed_text.items():
        if is_doc_path(p):
            continue
        if any(pat.search(ln) for ln in lines):
            return True
    return False


def _module_deleted(mod_name: str, scope: DiffScope) -> bool:
    rel_py = mod_name.replace(".", "/") + ".py"
    rel_init = mod_name.replace(".", "/") + "/__init__.py"
    return any(p == rel_py or p.endswith("/" + rel_py)
               or p == rel_init or p.endswith("/" + rel_init)
               for p in scope.deleted_paths)


# ------------------------------------------------------------ Report & entry points

@dataclass(frozen=True)
class DocSyncReport:
    """rco map --doc-sync: bidirectional docs <-> code report across trees and forest."""
    sha: str
    ignore: tuple[str, ...]
    dead_tree_refs: tuple[tuple[str, str, Span], ...]
    dead_forest_refs: tuple[tuple[str, str, Span], ...]
    undocumented_cli: tuple[Contract, ...]
    undocumented_routes: tuple[Contract, ...]
    undocumented_exports: tuple[Contract, ...]
    unlinked_modules: tuple[tuple[str, int], ...]
    undocumented_forest_modules: tuple[dict, ...]
    undocumented_entrypoints: tuple[tuple[str, str], ...]
    contracts_coverage: dict[str, dict[str, int]]
    sections_coverage: dict[str, int]
    forest_modules_total: int
    dead_symbol_refs: tuple[tuple[str, str, Span], ...] = ()
    suggested_docs: Mapping[str, str | None] = None  # type: ignore[assignment]
    diff_base: str | None = None
    diff_changed_files: int = 0
    strict: bool = False

    def __post_init__(self) -> None:
        if self.suggested_docs is None:
            object.__setattr__(self, "suggested_docs", {})

    def _sdoc(self, key: str) -> str | None:
        return self.suggested_docs.get(key)

    def has_findings(self) -> bool:
        return bool(
            self.dead_tree_refs
            or self.dead_symbol_refs
            or self.dead_forest_refs
            or self.undocumented_cli
            or self.undocumented_routes
            or self.undocumented_exports
            or self.unlinked_modules            or self.undocumented_forest_modules
            or self.undocumented_entrypoints
        )

    def to_obj(self) -> dict:
        obj: dict = {
            "schema": "rco.docsync/1",
            "sha": self.sha,
            "ignore": list(self.ignore),
            "docs_to_code": {
                "trees": [{"kind": "cli", "name": n, "command": c, "at": s.to_obj()}
                          for n, c, s in self.dead_tree_refs],
                "symbols": [{"kind": "symbol", "name": n, "owner": o, "at": s.to_obj()}
                            for n, o, s in self.dead_symbol_refs],
                "forest": [{"kind": k, "name": n, "at": s.to_obj()}
                           for k, n, s in self.dead_forest_refs],
            },
            "code_to_docs": {
                "trees": {
                    "cli": [{"kind": c.kind, "name": c.qn, "path": c.path,
                             "suggested_doc": self._sdoc(f"contract:{c.kind}:{c.path}:{c.qn}")}
                            for c in self.undocumented_cli],
                    "routes": [{"kind": c.kind, "name": c.qn, "path": c.path,
                                "suggested_doc": self._sdoc(f"contract:{c.kind}:{c.path}:{c.qn}")}
                               for c in self.undocumented_routes],
                    "exports": [{"kind": c.kind, "name": c.qn, "path": c.path,
                                 "suggested_doc": self._sdoc(f"contract:{c.kind}:{c.path}:{c.qn}")}
                                for c in self.undocumented_exports],
                    "unlinked_modules": [{"module": m, "public_contracts": n,
                                          "suggested_doc": self._sdoc(f"module:{m}")}
                                         for m, n in self.unlinked_modules],
                    "coverage": {
                        "contracts": self.contracts_coverage,
                        "sections": self.sections_coverage,
                    },
                },
                "forest": {
                    "modules_total": self.forest_modules_total,
                    "undocumented_modules": [
                        {**m, "suggested_doc": self._sdoc(f"forest:{m['id']}")}
                        for m in self.undocumented_forest_modules
                    ],
                    "undocumented_entrypoints": [
                        {"module": m, "entry_point": ep,
                         "suggested_doc": self._sdoc(f"entrypoint:{m}:{ep}")}
                        for m, ep in self.undocumented_entrypoints
                    ],
                },
            },
            "summary": {
                "docs_to_code_trees": len(self.dead_tree_refs) + len(self.dead_symbol_refs),
                "docs_to_code_cli": len(self.dead_tree_refs),
                "docs_to_code_symbols": len(self.dead_symbol_refs),
                "docs_to_code_forest": len(self.dead_forest_refs),
                "code_to_docs_cli": len(self.undocumented_cli),
                "code_to_docs_routes": len(self.undocumented_routes),
                "code_to_docs_exports": len(self.undocumented_exports),
                "code_to_docs_unlinked_modules": len(self.unlinked_modules),
                "code_to_docs_forest_modules": len(self.undocumented_forest_modules),
                "code_to_docs_forest_entrypoints": len(self.undocumented_entrypoints),
            },
        }
        if self.diff_base is not None:
            obj["diff"] = {
                "base": self.diff_base,
                "head": self.sha,
                "changed_files": self.diff_changed_files,
            }
        return obj

    def to_markdown(self) -> str:
        def _hint(key: str) -> str:
            doc = self._sdoc(key)
            return f" -> update `{doc}`" if doc else ""

        tree_dead = len(self.dead_tree_refs) + len(self.dead_symbol_refs)
        tree_gaps = (len(self.undocumented_cli) + len(self.undocumented_routes)
                     + len(self.undocumented_exports))
        hdr = f"# rco doc sync  (sha={self.sha[:12]}"
        if self.diff_base is not None:
            hdr += f", diff={self.diff_base[:12]}..{self.sha[:12]}, {self.diff_changed_files} changed files"
        hdr += ")"
        out = [
            hdr,
            "",
            (f"Summary: docs -> code: {tree_dead} tree "
             f"({len(self.dead_tree_refs)} cli, {len(self.dead_symbol_refs)} symbol), "
             f"{len(self.dead_forest_refs)} forest | "
             f"code -> docs: {tree_gaps} tree CLI/routes/exports "
             f"({len(self.unlinked_modules)} unlinked modules), "
             f"{len(self.undocumented_forest_modules)}/{self.forest_modules_total} forest modules, "
             f"{len(self.undocumented_entrypoints)} entrypoints"),
        ]
        if self.ignore:
            out.append("Ignore: " + ", ".join(f"`{g}`" for g in self.ignore))

        out += ["", "## Docs -> Code", "", f"### Trees ({tree_dead})", ""]
        tree_lines = (
            [f"- `{n}` under `{c}`: {s.label()}" for n, c, s in self.dead_tree_refs]
            + [f"- symbol `{n}` (not in `{o}`): {s.label()}" for n, o, s in self.dead_symbol_refs]
        )
        out += tree_lines or ["none"]

        out += ["", f"### Forest ({len(self.dead_forest_refs)})", ""]
        out += [f"- {k} `{n}`: {s.label()}" for k, n, s in self.dead_forest_refs] or ["none"]

        out += ["", "## Code -> Docs", "", "### Trees", ""]
        out += [f"#### Undocumented commands and flags ({len(self.undocumented_cli)})", ""]
        out += [
            f"- {c.kind} `{c.qn}` ({c.path}){_hint(f'contract:{c.kind}:{c.path}:{c.qn}')}"
            for c in self.undocumented_cli
        ] or ["none"]

        if self.undocumented_routes:
            out += ["", f"#### Undocumented routes ({len(self.undocumented_routes)})", ""]
            out += [
                f"- route `{c.qn}` ({c.path}){_hint(f'contract:{c.kind}:{c.path}:{c.qn}')}"
                for c in self.undocumented_routes
            ]

        if self.undocumented_exports:
            out += ["", f"#### Undocumented exports ({len(self.undocumented_exports)})", ""]
            out += [
                f"- export `{c.qn}` ({c.path}){_hint(f'contract:{c.kind}:{c.path}:{c.qn}')}"
                for c in self.undocumented_exports
            ]

        out += ["", f"#### Code modules with no doc links ({len(self.unlinked_modules)})", ""]
        out += [
            f"- `{m}` ({n} public contracts, 0 doc links){_hint(f'module:{m}')}"
            for m, n in self.unlinked_modules
        ] or ["none"]

        out += ["", "#### Coverage", "", "| language | public contracts | with an exact doc link |",
                "|---|---|---|"]
        out += [f"| {lang} | {v['total']} | {v['linked']} |"
                for lang, v in self.contracts_coverage.items()]
        sec = self.sections_coverage
        out += ["", f"Doc sections: {sec['total']}, with an exact link: {sec['linked']}"]

        out += ["", "### Forest", "",
                f"#### Undocumented modules ({len(self.undocumented_forest_modules)}/{self.forest_modules_total})",
                ""]
        out += [
            f"- `{m['id']}` (layer {m['layer']}){_hint(f'forest:{m["id"]}')}"
            for m in self.undocumented_forest_modules
        ] or ["none"]

        out += ["", f"#### Undocumented entrypoints ({len(self.undocumented_entrypoints)})", ""]
        out += [
            f"- `{ep}` in `{m}`{_hint(f'entrypoint:{m}:{ep}')}"
            for m, ep in self.undocumented_entrypoints
        ] or ["none"]
        return "\n".join(out) + "\n"

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.FINDINGS if (self.strict and self.has_findings()) else Exit.OK


def doc_sync(map_obj: Mapping, files: Mapping[str, bytes], sha: str,
             repo_paths: Iterable[str],
             flag_files: Mapping[str, bytes] | None = None,
             ignore: Sequence[str] = (),
             diff_scope: DiffScope | None = None,
             strict: bool = False) -> DocSyncReport:
    """Two-way docs <-> code consistency across trees and forest."""
    ignore_t = tuple(dict.fromkeys(g for g in ignore if g))
    pairs = list(contracts_of_map(map_obj))
    cs = [c for _, c in pairs if c.kind in _LINKED_KINDS]
    mod_map = modules_of_map(map_obj)
    ix = Index.build(cs, mod_map)

    all_ms = doc_mentions(files)
    ms = [m for m in all_ms if not _ignored(m.span.path, ignore_t)]
    md_ms = [m for m in ms if is_doc_path(m.span.path)]

    links = ix.links(ms)
    md_links = [ln for ln in links if is_doc_path(ln.mention.span.path)]
    by = spans_by_contract(links)
    md_by = spans_by_contract(md_links)

    chunks = _scan_markdown_chunks(files, ignore_t)
    dead_trees_list = _dead_cli_refs(chunks, ix)

    rpaths = set(repo_paths)
    rdirs, top_dirs = _repo_dirs(rpaths)
    forest_entries = list(map_obj.get("forest") or ())
    forest_ids = {e.get("id", "") for e in forest_entries if e.get("id")}
    known_modules = {m for m in mod_map.values() if m}
    pkg_prefixes: set[str] = set()
    pkg_roots: set[str] = set()
    for mn in known_modules:
        parts = mn.split(".")
        if len(parts) > 1 and parts[0].lower() not in _SKIP_FOREST_PARTS:
            pkg_roots.add(parts[0])
            for i in range(1, len(parts)):
                pkg_prefixes.add(".".join(parts[:i]))

    sym_table = _build_symbol_table(map_obj, mod_map)
    trunc_paths = _truncated_path_spans(chunks)
    dead_forest_list = _dead_forest_refs(
        md_ms, rpaths, rdirs, top_dirs, forest_ids, known_modules,
        pkg_prefixes, pkg_roots, ix, trunc_paths)
    dead_mod_keys = {(n, s) for k, n, s in dead_forest_list if k == "module"}
    dead_syms_list = [
        item for item in _dead_symbol_refs(chunks, sym_table, known_modules, pkg_prefixes, pkg_roots)
        if (item[0].rstrip("()"), item[2]) not in dead_mod_keys
    ]

    pub = sorted({c for c in cs if _public(c) and not _ignored(c.path, ignore_t)},
                 key=lambda c: (c.path, c.kind, c.qn))
    fl = [c for c in cs if c.kind == "flag" and not _fixture(c.path) and not _ignored(c.path, ignore_t)]
    fm = tuple(flag_mentions(fl, flag_files or {}))
    named = {c for c, hits in fm if hits and dict(c.attrs).get("decl") == "name_long"}
    undoc_cli_list = [c for c in pub if c.kind in ("command", "flag")
                      and c not in by and c not in named]
    undoc_routes_list = [c for c in pub if c.kind == "route" and c not in by]
    undoc_exports_list = sorted(
        {c for _, c in pairs if c.kind == "export" and _public(c)
         and not _ignored(c.path, ignore_t) and c not in by},
        key=lambda c: (c.path, c.qn))

    cov: dict[str, dict[str, int]] = {}
    for c in pub:
        row = cov.setdefault(lang_of(c.path) or "other", {"total": 0, "linked": 0})
        row["total"] += 1
        row["linked"] += c in by

    trees_by_mod = {t.get("module", ""): t for t in map_obj.get("trees") or ()}
    code_entries = [e for e in forest_entries
                    if _is_code_forest_module(e, trees_by_mod.get(e.get("id", "")), ignore_t)]
    path_to_mod = {
        n.get("path", ""): t.get("module", "")
        for t in map_obj.get("trees") or ()
        for n in t.get("nodes") or ()
        if n.get("path")
    }
    mod_to_paths: dict[str, set[str]] = {}
    for p, mid in path_to_mod.items():
        mod_to_paths.setdefault(mid, set()).add(p)

    code_mod_ids = {e["id"] for e in code_entries}
    mod_totals: dict[str, int] = {}
    mod_linked: dict[str, int] = {}
    for c in pub:
        mid = path_to_mod.get(c.path, "")
        if mid in code_mod_ids:
            mod_totals[mid] = mod_totals.get(mid, 0) + 1
            if c in md_by:
                mod_linked[mid] = mod_linked.get(mid, 0) + 1
    unlinked_mods_list = sorted(
        (mid, total) for mid, total in mod_totals.items() if mod_linked.get(mid, 0) == 0)

    linked_at: dict[str, list[Span]] = {}
    for ln in links:
        linked_at.setdefault(ln.mention.span.path, []).append(ln.mention.span)
    doc_paths = [p for p in sorted(files) if is_doc_path(p) and not _ignored(p, ignore_t)]
    secs = _sections_all(files, doc_paths)
    hit = sum(1 for s in secs if any(t.start <= s.end and s.start <= t.end
                                     for t in linked_at.get(s.path, ())))

    linked_paths = {c.path for c in md_by}
    doc_mods = _documented_forest_modules(code_entries, trees_by_mod, md_ms, linked_paths, mod_map)
    undoc_forest_list = [
        {"id": e["id"], "layer": e.get("layer", 0),
         "entry_points": list(e.get("entry_points") or ()),
         "owns": dict(e.get("owns") or {})}
        for e in code_entries if e["id"] not in doc_mods
    ]
    linked_cmds = {c.qn for c in md_by if c.kind == "command"}
    undoc_eps_list = _documented_entrypoints(code_entries, md_ms, linked_cmds)
    if diff_scope is not None:
        dead_trees_list = [
            (n, c, s) for n, c, s in dead_trees_list
            if _span_in_added(s, diff_scope)
            or _token_in_removed_code(n, diff_scope, quoted=not n.startswith("-"))
        ]
        dead_syms_list = [
            (n, o, s) for n, o, s in dead_syms_list
            if (_span_in_added(s, diff_scope)
                or _module_deleted(o.rsplit(".", 1)[0] if o not in known_modules else o, diff_scope)
                or _token_in_removed_code(n.rstrip("()").rsplit(".", 1)[-1], diff_scope))
        ]
        dead_forest_list = [
            (k, n, s) for k, n, s in dead_forest_list
            if (_span_in_added(s, diff_scope)
                or (k == "path" and (n in diff_scope.deleted_paths
                                     or any(p.startswith(n + "/") for p in diff_scope.deleted_paths)))
                or (k == "module" and (_module_deleted(n, diff_scope)
                                       or _token_in_removed_code(n, diff_scope))))
        ]

        def _contract_in_diff(c: Contract) -> bool:
            if c.path not in diff_scope.changed_paths:
                return False
            if c.path not in diff_scope.base_paths:
                return True
            added = diff_scope.added_lines.get(c.path)
            if not added or not c.lines:
                return True
            return any(c.lines[0] <= ln <= c.lines[1] for ln in added)

        undoc_cli_list = [c for c in undoc_cli_list if _contract_in_diff(c)]
        undoc_routes_list = [c for c in undoc_routes_list if _contract_in_diff(c)]
        undoc_exports_list = [c for c in undoc_exports_list if _contract_in_diff(c)]

        touched_mods = {
            mid for mid, paths in mod_to_paths.items()
            if paths & diff_scope.changed_paths
        }
        unlinked_mods_list = [(m, n) for m, n in unlinked_mods_list if m in touched_mods]
        undoc_forest_list = [m for m in undoc_forest_list if m["id"] in touched_mods]
        undoc_eps_list = [(m, ep) for m, ep in undoc_eps_list if m in touched_mods]

    suggester = _DocSuggester(md_links, doc_paths, path_to_mod)
    suggested: dict[str, str | None] = {}
    for c in (*undoc_cli_list, *undoc_routes_list, *undoc_exports_list):
        suggested[f"contract:{c.kind}:{c.path}:{c.qn}"] = suggester.suggest(c.path, c.kind)
    for m, _ in unlinked_mods_list:
        suggested[f"module:{m}"] = suggester.suggest(module_id=m, kind="forest")
    for m in undoc_forest_list:
        suggested[f"forest:{m['id']}"] = suggester.suggest(module_id=m["id"], kind="forest")
    for m, ep in undoc_eps_list:
        suggested[f"entrypoint:{m}:{ep}"] = suggester.suggest(module_id=m, kind="cli")

    return DocSyncReport(
        sha=sha,
        ignore=ignore_t,
        dead_tree_refs=tuple(dead_trees_list),
        dead_symbol_refs=tuple(dead_syms_list),
        dead_forest_refs=tuple(dead_forest_list),
        undocumented_cli=tuple(undoc_cli_list),
        undocumented_routes=tuple(undoc_routes_list),
        undocumented_exports=tuple(undoc_exports_list),
        unlinked_modules=tuple(unlinked_mods_list),
        undocumented_forest_modules=tuple(undoc_forest_list),
        undocumented_entrypoints=tuple(undoc_eps_list),
        contracts_coverage=dict(sorted(cov.items())),
        sections_coverage={"total": len(secs), "linked": hit},
        forest_modules_total=len(code_entries),
        suggested_docs=suggested,
        diff_base=diff_scope.base if diff_scope is not None else None,
        diff_changed_files=len(diff_scope.changed_paths) if diff_scope is not None else 0,
        strict=strict,
    )


def run_doc_sync(report, repo: Path, sha: str | None,
                 cli_ignore: Sequence[str] = (),
                 diff_base: str | None = None,
                 strict: bool = False) -> DocSyncReport:
    """Entry point for `rco map --doc-sync`, using one facts scope and one Sources."""
    from rco.core import config
    from rco.store.facts import active as facts_active, scope as facts_scope
    if sha and facts_active() is None:
        with facts_scope():
            return run_doc_sync(report, repo, sha, cli_ignore, diff_base=diff_base, strict=strict)
    cfg = config.load(repo)
    ignore = (*cfg.docs_ignore, *cli_ignore)
    if not sha:
        return doc_sync(report.to_obj(), {}, "", (), {}, ignore, strict=strict)
    ents = [e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    repo_paths = [e.path for e in ents]
    scope = None
    if diff_base is not None:
        resolved_base = _resolve_diff_base(repo, sha, diff_base)
        scope = _build_diff_scope(repo, resolved_base, sha, set(repo_paths))
    files = doc_files(repo, sha, flag_text=True)
    flag_files = files.subset(is_flag_text_path)
    return doc_sync(
        report.to_obj(), files, sha, repo_paths, flag_files, ignore,
        diff_scope=scope, strict=strict,
    )
