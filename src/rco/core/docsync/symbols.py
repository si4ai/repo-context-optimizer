"""Docs -> Code: dead qualified symbol, class member, and diff-removed bare symbol mentions."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rco.core.doclinks import Span, _fixture, is_doc_path
from rco.registry import lang_of, pick

from rco.core.docsync.chunks import _Chunk
from rco.core.docsync.cli_refs import _has_placeholder
from rco.core.docsync.constants import (
    _COMMON_OBJECT_ATTRS,
    _FILE_EXTS,
    _GENERIC_VAR_NAMES,
    _MEMBER_SEP_RE,
    _QUAL_SYM_RE,
    _STDLIB_NAMES,
)
from rco.core.docsync.diff_scope import DiffScope

# Modifiers may repeat in any order. const is both a modifier (Rust pub const fn) and a
# declaration keyword (const NAME =); the group is greedy but backtracks, so a const,
# let or var binding still matches its own alternative. leading or interleaved
# attributes (@objc func x) are skipped too.
# multi-language symbol declaration patterns matched against removed diff lines
# so bare backtick renames/deletions are flagged with near-zero false positives.
# The declaration keyword is anchored at the start of the stripped line, after optional
# modifiers, so prose inside a line is never a declaration.
_DECL_MODIFIERS = (
    r"(?:(?:export|default|public|private|protected|internal|static|final|abstract|"
    r"async|unsafe|extern|open|override|sealed|partial|data|inline|suspend|const|declare|"
    r"fileprivate|mutating|@[A-Za-z_][\w.]*(?:\([^)]*\))?|pub(?:\([^)]*\))?)\s+)*"
)
_REMOVED_DECL_RE = re.compile(
    r"^" + _DECL_MODIFIERS + r"(?:"
    r"(?:def|function)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|fn\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)"
    r"|fun\s+(?:<[^>]*>\s*)?([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:class|struct|interface|type|enum|trait|record|protocol)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:const|let|var|static)\s+(?:mut\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?::|=)"
    r")"
)
# removed lines that are comments or string/docstring literals declare nothing
_REMOVED_PROSE_PREFIXES = ("#", "//", "/*", "*", "--", chr(34) * 3, chr(39) * 3, chr(34), chr(39))
_BARE_SYM_RE = re.compile(
    r"(?<![A-Za-z0-9_./:#-])([A-Za-z_][A-Za-z0-9_]*)(\(\))?(?![A-Za-z0-9_./:#-])"
)


@dataclass(frozen=True)
class _SymbolTable:
    mod_symbols: dict[str, set[str]]
    mod_submodules: dict[str, set[str]]
    mod_leaf_map: dict[str, list[str]]
    pkg_leaf_map: dict[str, list[str]]
    pkg_symbols: dict[str, set[str]]
    go_pkgs: set[str]
    all_symbols: set[str]
    class_members: dict[str, set[str]]
    class_counts: dict[str, int]
    class_bases: dict[str, set[str]]
    mod_to_path: dict[str, str]
    # full class names (Ruby `Acme::Widget`) by their last name, and the language of each file
    class_leaf: dict[str, set[str]] = None  # type: ignore[assignment]
    path_lang: dict[str, str] = None  # type: ignore[assignment]
    class_langs: dict[str, set[str]] = None  # type: ignore[assignment]
    # declared namespaces / packages (C# `Acme.Core`, Java `org.example`, PHP `Acme\Lib`,
    # Go package clause) -> the types and functions declared in them, and type -> members
    ns_symbols: dict[str, set[str]] = None  # type: ignore[assignment]
    ns_members: dict[tuple[str, str], set[str]] = None  # type: ignore[assignment]


def _src_module_key(path: str) -> str:
    """Dotted module key for a non-Python source path (e.g. src/price.rs -> src.price)."""
    if not path or not lang_of(path):
        return ""
    stem = path.rsplit(".", 1)[0] if "." in path.rsplit("/", 1)[-1] else path
    parts = [p for p in stem.split("/") if p]
    if len(parts) > 1 and parts[-1] in ("mod", "index", "__init__"):
        parts = parts[:-1]
    return ".".join(parts)


def _build_symbol_table(map_obj: Mapping, mod_map: Mapping[str, str]) -> _SymbolTable:
    """Build module, package, and class symbol tables from map_obj (zero extra blob reads)."""
    mod_symbols: dict[str, set[str]] = {}
    mod_submodules: dict[str, set[str]] = {}
    mod_leaf_map: dict[str, list[str]] = {}
    pkg_leaf_map: dict[str, list[str]] = {}
    pkg_symbols: dict[str, set[str]] = {}
    go_pkgs: set[str] = set()
    all_symbols: set[str] = set()
    class_members: dict[str, set[str]] = {}
    class_counts: dict[str, int] = {}
    class_bases: dict[str, set[str]] = {}
    mod_to_path: dict[str, str] = {}
    class_leaf: dict[str, set[str]] = {}
    path_lang: dict[str, str] = {}
    class_langs: dict[str, set[str]] = {}
    ns_symbols: dict[str, set[str]] = {}
    ns_members: dict[tuple[str, str], set[str]] = {}
    file_ns: dict[str, str] = {}

    # merge Python mod_map with derived dotted keys for non-Python srcmodule files
    full_mod_map: dict[str, str] = dict(mod_map)
    for t in map_obj.get("trees") or ():
        for n in t.get("nodes") or ():
            p = n.get("path") or ""
            if p and n.get("kind") == "srcmodule":
                at = n.get("attrs") or {}
                ns = str(at.get("namespace") or at.get("package") or "").replace(chr(92), ".")
                if ns:
                    file_ns[p] = ns
                if at.get("lang"):
                    path_lang[p] = str(at.get("lang"))
            if p and p not in full_mod_map and n.get("kind") == "srcmodule":
                k = _src_module_key(p)
                if k:
                    full_mod_map[p] = k

    pkg_prefixes_seen: set[str] = set()
    for path, mn in full_mod_map.items():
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
            if not _fixture(path):
                if parent not in pkg_prefixes_seen:
                    pkg_prefixes_seen.add(parent)
                    pkg_leaf_map.setdefault(parts[i - 1], []).append(parent)
                lang = lang_of(path)
                if lang and pick(lang).package_scope and i == len(parts) - 1:
                    go_pkgs.add(parent)

    def walk(nodes: Iterable[Mapping], file_path: str, cur_class: str) -> None:
        mn = full_mod_map.get(file_path, "")
        is_test = _fixture(file_path)
        for n in nodes:
            here = n.get("path") or file_path
            mn_here = full_mod_map.get(here, mn)
            kind = n.get("kind", "")
            name = n.get("name", "")
            if name and kind in ("function", "class", "constant", "export", "field"):
                if mn_here:
                    mod_symbols.setdefault(mn_here, set()).add(name)
                if not is_test:
                    all_symbols.add(name)
            ns_here = file_ns.get(here, "")
            # a namespace declared only in test or fixture files (a fixture `package app`)
            # is not a namespace of the documented code: counting it would flag framework
            # prose such as `app.route`. precision-biased: a dead reference into a
            # namespace that exists only in tests or fixtures is missed, rather than
            # reporting prose that names no production namespace as dead.
            if (ns_here and name and kind in ("function", "class", "constant", "export", "field")
                    and not cur_class and not _fixture(here)):
                ns_symbols.setdefault(ns_here, set()).add(name)
                parts_ns = ns_here.split(".")
                for i in range(1, len(parts_ns)):
                    ns_symbols.setdefault(".".join(parts_ns[:i]), set()).add(parts_ns[i])
            if (cur_class and ns_here and name and kind in ("method", "function", "field", "constant")
                    and not _fixture(here)):
                ns_members.setdefault((ns_here, cur_class), set()).add(name)
            if kind == "class" and name:
                if not is_test:
                    class_counts[name] = class_counts.get(name, 0) + 1
                    leaf = name.replace(chr(92), "::").rsplit("::", 1)[-1]
                    class_leaf.setdefault(leaf, set()).add(name)
                    class_langs.setdefault(name, set()).add(path_lang.get(here, ""))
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
                    all_symbols.add(name)
            walk(n.get("children") or (), here, cur_class)

    for t in map_obj.get("trees") or ():
        walk(t.get("nodes") or (), "", "")

    # aggregate direct child module symbols onto their parent package prefix (for Go
    # multi-file packages and Rust mod.rs/directory modules).
    for mn, syms in mod_symbols.items():
        if "." in mn:
            parent = mn.rsplit(".", 1)[0]
            pkg_symbols.setdefault(parent, set()).update(syms)

    return _SymbolTable(
        mod_symbols=mod_symbols,
        mod_submodules=mod_submodules,
        mod_leaf_map=mod_leaf_map,
        pkg_leaf_map=pkg_leaf_map,
        pkg_symbols=pkg_symbols,
        go_pkgs=go_pkgs,
        all_symbols=all_symbols,
        class_members=class_members,
        class_counts=class_counts,
        class_bases=class_bases,
        mod_to_path=mod_to_path,
        class_leaf=class_leaf,
        path_lang=path_lang,
        class_langs=class_langs,
        ns_symbols=ns_symbols,
        ns_members=ns_members,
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



def _ns_dead_ref(raw: str, called: bool, sym_table: _SymbolTable) -> tuple[str, str] | None | bool:
    """Check a reference qualified by a declared namespace or package.

    Returns (ref, owner) when dead, None when the namespace resolves it, and False when
    the reference names no declared namespace (the caller keeps its own checks).

    Precision-biased: a reference is flagged only when its qualifier is exactly one
    namespace or package declared in the tree (a C# or PHP namespace, a Java or Go
    package), or that namespace plus one type declared in it, and the named type or
    member is declared nowhere in that namespace. anything else (an unknown qualifier,
    a namespace prefix, a nested namespace) is left alone rather than guessed dead.
    """
    sep = chr(92) if chr(92) in raw else "."
    if sep == "." and ("." not in raw or "::" in raw or "#" in raw):
        return False
    parts = [x for x in raw.split(sep) if x]
    if "::" in parts[-1] or "#" in parts[-1]:
        # PHP namespaced `Class::method`: the member is checked on the namespaced class
        cls, member = _MEMBER_SEP_RE.split(parts[-1], 1)
        parts = [*parts[:-1], cls]
        if len(parts) < 2:
            return False
        owner = ".".join(parts[:-1])
        if owner not in sym_table.ns_symbols or cls not in sym_table.ns_symbols[owner]:
            return False
        members = sym_table.ns_members.get((owner, cls))
        if members is None or member in members or member in _COMMON_OBJECT_ATTRS:
            return None
        return raw + ("()" if called else ""), ".".join((owner, cls))
    if len(parts) < 2:
        return False
    ns_all = sym_table.ns_symbols
    owner = ".".join(parts[:-1])
    leaf = parts[-1]
    if owner in ns_all:
        if leaf in ns_all[owner] or leaf in _STDLIB_NAMES:
            return None
        return raw + ("()" if called else ""), owner
    if len(parts) >= 3:
        ns = ".".join(parts[:-2])
        typ = parts[-2]
        if ns in ns_all and typ in ns_all[ns]:
            members = sym_table.ns_members.get((ns, typ))
            if members is None:
                return None
            if leaf in members or leaf in _COMMON_OBJECT_ATTRS:
                return None
            return raw + ("()" if called else ""), sep.join((ns, typ))
    dotted_owner = owner.replace(chr(92), ".")
    if any(k == dotted_owner or k.startswith(dotted_owner + ".") for k in ns_all):
        return None
    return False


def _dead_member_ref(raw: str, called: bool, sym_table: _SymbolTable,
                     pkg_prefixes: set[str] | None = None) -> tuple[str, str] | None:
    """(reference as written, owner) when `Class::member`, `Class#member`, or `mod::symbol`
    names a member or symbol that the unique matching class, module, or package does not have.
    Only the last two names are read, so `crate::mod::fn` is checked like `mod::fn`.
    """
    parts = [p for p in _MEMBER_SEP_RE.split(raw) if p]
    if "." in raw or len(parts) < 2:
        return None
    head, member = parts[-2:]
    if member.startswith("_"):
        return None
    if head[0].isupper() and any(c.islower() for c in head) and head.lower() not in _GENERIC_VAR_NAMES:
        # a namespaced class written in full (`Acme::Widget#spin`) is checked against that
        # class, not against another class that only shares its last name.
        full = "::".join(parts[:-1])
        if len(parts) > 2 and full in sym_table.class_members:
            if (member in _COMMON_OBJECT_ATTRS or member in sym_table.class_counts
                    or _class_has_member(full, member, sym_table)):
                return None
            return raw + ("()" if called else ""), full
        # classes stored under a namespaced name (Ruby `Acme::Widget`) count for their last name
        named = set(sym_table.class_leaf.get(head, ()))
        if len(parts) > 2 and named and full not in named and head not in named:
            return None  # the qualifier names no known class: precision, do not guess
        if len(named) > 1 or (named and head not in named and sym_table.class_counts.get(head, 0) == 0):
            if len(named) != 1:
                return None
            only = next(iter(named))
            if member in _COMMON_OBJECT_ATTRS or _class_has_member(only, member, sym_table):
                return None
            return raw + ("()" if called else ""), only
        if sym_table.class_counts.get(head) != 1:
            return None
        # polyglot collision: the one class with this short name is namespaced elsewhere,
        # or classes with this name exist in more than one language
        if len(sym_table.class_langs.get(head, ())) > 1:
            return None
        if named - {head} and head not in named:
            return None
        if (member in _COMMON_OBJECT_ATTRS or member in sym_table.class_counts
                or _class_has_member(head, member, sym_table)):
            return None
        return raw + ("()" if called else ""), head
    # rust / c++ / php lowercase module-qualified `mod::symbol` (never an instance var)
    if "::" in raw and head.islower() and len(head) >= 3 and head not in _STDLIB_NAMES:
        mods = sym_table.mod_leaf_map.get(head, [])
        if len(mods) == 1:
            full_mod = mods[0]
            if (member in sym_table.mod_symbols.get(full_mod, ())
                    or member in sym_table.mod_submodules.get(full_mod, ())
                    or (pkg_prefixes and full_mod in pkg_prefixes
                        and _in_package_submodules(full_mod, member, sym_table))):
                return None
            return raw + ("()" if called else ""), full_mod
        pkgs = sym_table.pkg_leaf_map.get(head, [])
        if len(pkgs) == 1:
            pkg = pkgs[0]
            if (member in sym_table.pkg_symbols.get(pkg, ())
                    or member in sym_table.mod_submodules.get(pkg, ())
                    or _in_package_submodules(pkg, member, sym_table)):
                return None
            return raw + ("()" if called else ""), pkg
    return None


def _dead_symbol_refs(chunks: Sequence[_Chunk], sym_table: _SymbolTable,
                      known_modules: set[str], pkg_prefixes: set[str],
                      pkg_roots: set[str]) -> list[tuple[str, str, Span]]:
    """(symbol, owner, span) for dead qualified symbol references in inline backticks.

    Checks `pkg.mod.symbol`, `pkg.mod.Class.method`, `module.func()`, `ClassName.method`,
    Go `pkg.ExportedSymbol`, and `Class::member` / `mod::symbol` / `Class#member`,
    only in inline Markdown backticks (never code fences) to maintain high precision.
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
            if chr(92) in raw:
                ns_dead = _ns_dead_ref(raw, called, sym_table)
                if ns_dead:
                    out.append((ns_dead[0], ns_dead[1], ch.span))
                continue
            if _MEMBER_SEP_RE.search(raw):
                dead = _dead_member_ref(raw, called, sym_table, pkg_prefixes)
                if dead:
                    out.append((dead[0], dead[1], ch.span))
                continue
            ns_dead = _ns_dead_ref(raw, called, sym_table)
            if ns_dead is not False:
                if ns_dead:
                    out.append((ns_dead[0], ns_dead[1], ch.span))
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
                # go package-qualified exported symbol: `store.NoSuch()` / `store.NoSuch`.
                # requiring an uppercase member + a Go package dir avoids false positives on
                # Python/JS instance calls like `store.get()`.
                if (head.islower() and len(head) >= 3 and member[0].isupper()
                        and head not in _STDLIB_NAMES):
                    go_hits = [p for p in sym_table.pkg_leaf_map.get(head, ())
                               if p in sym_table.go_pkgs]
                    if len(go_hits) == 1:
                        pkg = go_hits[0]
                        if (member not in sym_table.pkg_symbols.get(pkg, ())
                                and member not in sym_table.mod_submodules.get(pkg, ())):
                            out.append((raw + ("()" if called else ""), pkg, ch.span))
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


def _removed_decl_names(diff_scope: DiffScope) -> set[str]:
    """symbol names declared on removed non-doc lines in `diff_scope`."""
    removed: set[str] = set()
    for path, lines in diff_scope.removed_text.items():
        if is_doc_path(path):
            continue
        for line in lines:
            code = line.strip()
            if code.startswith(_REMOVED_PROSE_PREFIXES):
                continue
            m = _REMOVED_DECL_RE.match(code)
            if m is None:
                continue
            name = next((g for g in m.groups() if g), "")
            if name and len(name) >= 4 and not name.startswith("_"):
                removed.add(name)
    return removed


def _dead_bare_removed_refs(chunks: Sequence[_Chunk], sym_table: _SymbolTable,
                            diff_scope: DiffScope) -> list[tuple[str, str, Span]]:
    """(symbol, owner, span) for bare inline-backtick symbols whose declarations were
    removed in `diff_scope` and are no longer defined anywhere in `sym_table` at HEAD.

    Precision-vs-recall tradeoff: full-repo bare backtick scanning would fire heavily on
    prose and config tokens, so bare checks are scoped strictly to symbols whose
    declarations were removed in `diff_scope` (high precision, high recall on renames).
    """
    gone = (
        _removed_decl_names(diff_scope)
        - sym_table.all_symbols
        - _GENERIC_VAR_NAMES
        - _COMMON_OBJECT_ATTRS
        - _STDLIB_NAMES
    )
    if not gone:
        return []
    out: list[tuple[str, str, Span]] = []
    for ch in chunks:
        if ch.fenced:
            continue
        if "://" in ch.text or "/" in ch.text or _has_placeholder(ch.text):
            continue
        for m in _BARE_SYM_RE.finditer(ch.text):
            raw = m.group(1)
            if raw in gone:
                called = bool(m.group(2))
                out.append((raw + ("()" if called else ""), "removed-in-diff", ch.span))
    return sorted(set(out), key=lambda d: (d[2], d[0], d[1]))
