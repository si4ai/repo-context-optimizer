"""Docs -> Code: dead qualified symbol and class member mentions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rco.core.doclinks import Span, _fixture
from rco.registry import lang_of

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
