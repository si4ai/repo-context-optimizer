"""Forest paths and modules: dead doc mentions, documented modules and entrypoints."""
from __future__ import annotations

import re
from typing import Iterable, Mapping, Sequence

from rco.core.doclinks import (
    Index,
    Mention,
    Span,
    is_doc_path,
    norm,
)
from rco.registry import lang_of

from rco.core.docsync.chunks import _Chunk
from rco.core.docsync.constants import (
    _ALL_CAPS_RE,
    _DOTTED_RE,
    _FILE_EXTS,
    _PLACEHOLDER_CHARS,
    _WELL_KNOWN_CAPS_STEMS,
)
from rco.core.docsync.paths import _pkg_rel_paths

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
