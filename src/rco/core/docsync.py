"""Two-way docs <-> code consistency across trees and forest (`rco map --doc-sync`).

Checks both directions deterministically with zero duplicate blob reads:
- Docs -> Code:
  - Trees: dead CLI subcommand and flag mentions in Markdown docs (reusing doclinks.dead_refs).
  - Forest: dead repo file/directory paths and dead dotted module references in Markdown docs.
- Code -> Docs:
  - Trees: undocumented public commands, flags, routes, exports, and code modules whose
    public contracts have no doc link.
  - Forest: undocumented code subsystems/modules and undocumented entrypoints.

Default output is compact Markdown (for an agent to ingest whole); --format json emits
the structured rco.docsync/1 object for programmatic slicing.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from rco.core import gitread
from rco.core.doclinks import (
    Contract,
    Index,
    Mention,
    Span,
    _LINKED_KINDS,
    _PY,
    _fixture,
    _public,
    _sections_all,
    contracts_of_map,
    dead_refs,
    doc_files,
    doc_mentions,
    flag_mentions,
    is_doc_path,
    is_flag_text_path,
    modules_of_map,
    norm,
    spans_by_contract,
)
from rco.registry import lang_of

__all__ = ["DocSyncReport", "doc_sync", "run_doc_sync"]

_CODE_NODE_KINDS = frozenset({
    "pymodule", "srcmodule", "command", "route", "table", "class", "function", "export",
})
_SKIP_FOREST_PARTS = frozenset({
    "test", "tests", "fixture", "fixtures", "testdata", "docs", "doc",
})
_DOTTED_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
_PLACEHOLDER_CHARS = frozenset("*?<>{}$")
_FILE_EXTS = frozenset({
    "md", "markdown", "json", "toml", "yml", "yaml", "txt", "db", "lock", "cfg", "ini",
    "csv", "html", "xml", "env", "log", "sock", "map", "forest", "out", "in", "bak",
    "tmp", "whl", "gz", "zip",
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


def _dead_forest_refs(mentions: Iterable[Mention], repo_paths: set[str],
                      repo_dirs: set[str], top_dirs: set[str],
                      forest_ids: set[str], known_modules: set[str],
                      pkg_prefixes: set[str], pkg_roots: set[str],
                      ix: Index) -> list[tuple[str, str, Span]]:
    """(kind, name, span) for Markdown mentions of repo paths or dotted modules that do not exist."""
    pkg_rel = _pkg_rel_paths(repo_paths) | _pkg_rel_paths(repo_dirs)
    out: list[tuple[str, str, Span]] = []
    for m in mentions:
        if m.span.path.endswith(_PY):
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
        if m.span.path.endswith(_PY):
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
        if m.span.path.endswith(_PY):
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

    def to_obj(self) -> dict:
        return {
            "schema": "rco.docsync/1",
            "sha": self.sha,
            "ignore": list(self.ignore),
            "docs_to_code": {
                "trees": [{"kind": "cli", "name": n, "command": c, "at": s.to_obj()}
                          for n, c, s in self.dead_tree_refs],
                "forest": [{"kind": k, "name": n, "at": s.to_obj()}
                           for k, n, s in self.dead_forest_refs],
            },
            "code_to_docs": {
                "trees": {
                    "cli": [{"kind": c.kind, "name": c.qn, "path": c.path}
                            for c in self.undocumented_cli],
                    "routes": [{"kind": c.kind, "name": c.qn, "path": c.path}
                               for c in self.undocumented_routes],
                    "exports": [{"kind": c.kind, "name": c.qn, "path": c.path}
                                for c in self.undocumented_exports],
                    "unlinked_modules": [{"module": m, "public_contracts": n}
                                         for m, n in self.unlinked_modules],
                    "coverage": {
                        "contracts": self.contracts_coverage,
                        "sections": self.sections_coverage,
                    },
                },
                "forest": {
                    "modules_total": self.forest_modules_total,
                    "undocumented_modules": list(self.undocumented_forest_modules),
                    "undocumented_entrypoints": [
                        {"module": m, "entry_point": ep}
                        for m, ep in self.undocumented_entrypoints
                    ],
                },
            },
            "summary": {
                "docs_to_code_trees": len(self.dead_tree_refs),
                "docs_to_code_forest": len(self.dead_forest_refs),
                "code_to_docs_cli": len(self.undocumented_cli),
                "code_to_docs_routes": len(self.undocumented_routes),
                "code_to_docs_exports": len(self.undocumented_exports),
                "code_to_docs_unlinked_modules": len(self.unlinked_modules),
                "code_to_docs_forest_modules": len(self.undocumented_forest_modules),
                "code_to_docs_forest_entrypoints": len(self.undocumented_entrypoints),
            },
        }

    def to_markdown(self) -> str:
        tree_gaps = (len(self.undocumented_cli) + len(self.undocumented_routes)
                     + len(self.undocumented_exports))
        out = [
            f"# rco doc sync  (sha={self.sha[:12]})",
            "",
            (f"Summary: docs -> code: {len(self.dead_tree_refs)} tree, "
             f"{len(self.dead_forest_refs)} forest | "
             f"code -> docs: {tree_gaps} tree CLI/routes/exports "
             f"({len(self.unlinked_modules)} unlinked modules), "
             f"{len(self.undocumented_forest_modules)}/{self.forest_modules_total} forest modules, "
             f"{len(self.undocumented_entrypoints)} entrypoints"),
        ]
        if self.ignore:
            out.append("Ignore: " + ", ".join(f"`{g}`" for g in self.ignore))

        out += ["", "## Docs -> Code", "", f"### Trees ({len(self.dead_tree_refs)})", ""]
        out += [f"- `{n}` under `{c}`: {s.label()}" for n, c, s in self.dead_tree_refs] or ["none"]

        out += ["", f"### Forest ({len(self.dead_forest_refs)})", ""]
        out += [f"- {k} `{n}`: {s.label()}" for k, n, s in self.dead_forest_refs] or ["none"]

        out += ["", "## Code -> Docs", "", "### Trees", ""]
        out += [f"#### Undocumented commands and flags ({len(self.undocumented_cli)})", ""]
        out += [f"- {c.kind} `{c.qn}` ({c.path})" for c in self.undocumented_cli] or ["none"]

        if self.undocumented_routes:
            out += ["", f"#### Undocumented routes ({len(self.undocumented_routes)})", ""]
            out += [f"- route `{c.qn}` ({c.path})" for c in self.undocumented_routes]

        if self.undocumented_exports:
            out += ["", f"#### Undocumented exports ({len(self.undocumented_exports)})", ""]
            out += [f"- export `{c.qn}` ({c.path})" for c in self.undocumented_exports]

        out += ["", f"#### Code modules with no doc links ({len(self.unlinked_modules)})", ""]
        out += [f"- `{m}` ({n} public contracts, 0 doc links)"
                for m, n in self.unlinked_modules] or ["none"]

        out += ["", "#### Coverage", "", "| language | public contracts | with an exact doc link |",
                "|---|---|---|"]
        out += [f"| {lang} | {v['total']} | {v['linked']} |"
                for lang, v in self.contracts_coverage.items()]
        sec = self.sections_coverage
        out += ["", f"Doc sections: {sec['total']}, with an exact link: {sec['linked']}"]

        out += ["", "### Forest", "",
                f"#### Undocumented modules ({len(self.undocumented_forest_modules)}/{self.forest_modules_total})",
                ""]
        out += [f"- `{m['id']}` (layer {m['layer']})"
                for m in self.undocumented_forest_modules] or ["none"]

        out += ["", f"#### Undocumented entrypoints ({len(self.undocumented_entrypoints)})", ""]
        out += [f"- `{ep}` in `{m}`"
                for m, ep in self.undocumented_entrypoints] or ["none"]
        return "\n".join(out) + "\n"

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.OK


def doc_sync(map_obj: Mapping, files: Mapping[str, bytes], sha: str,
             repo_paths: Iterable[str],
             flag_files: Mapping[str, bytes] | None = None,
             ignore: Sequence[str] = ()) -> DocSyncReport:
    """Two-way docs <-> code consistency across trees and forest."""
    ignore_t = tuple(dict.fromkeys(g for g in ignore if g))
    pairs = list(contracts_of_map(map_obj))
    cs = [c for _, c in pairs if c.kind in _LINKED_KINDS]
    mod_map = modules_of_map(map_obj)
    ix = Index.build(cs, mod_map)

    all_ms = doc_mentions(files)
    ms = [m for m in all_ms if not _ignored(m.span.path, ignore_t)]
    md_ms = [m for m in ms if not m.span.path.endswith(_PY)]

    links = ix.links(ms)
    md_links = [ln for ln in links if not ln.mention.span.path.endswith(_PY)]
    by = spans_by_contract(links)
    md_by = spans_by_contract(md_links)

    dead_trees = tuple(sorted(set(dead_refs(ix, md_ms)), key=lambda d: (d[2], d[0])))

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
    dead_forest = tuple(_dead_forest_refs(
        md_ms, rpaths, rdirs, top_dirs, forest_ids, known_modules, pkg_prefixes, pkg_roots, ix))

    pub = sorted({c for c in cs if _public(c) and not _ignored(c.path, ignore_t)},
                 key=lambda c: (c.path, c.kind, c.qn))
    fl = [c for c in cs if c.kind == "flag" and not _fixture(c.path) and not _ignored(c.path, ignore_t)]
    fm = tuple(flag_mentions(fl, flag_files or {}))
    named = {c for c, hits in fm if hits and dict(c.attrs).get("decl") == "name_long"}
    undoc_cli = tuple(c for c in pub if c.kind in ("command", "flag")
                      and c not in by and c not in named)
    undoc_routes = tuple(c for c in pub if c.kind == "route" and c not in by)
    undoc_exports = tuple(sorted(
        {c for _, c in pairs if c.kind == "export" and _public(c)
         and not _ignored(c.path, ignore_t) and c not in by},
        key=lambda c: (c.path, c.qn)))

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
    code_mod_ids = {e["id"] for e in code_entries}
    mod_totals: dict[str, int] = {}
    mod_linked: dict[str, int] = {}
    for c in pub:
        mid = path_to_mod.get(c.path, "")
        if mid in code_mod_ids:
            mod_totals[mid] = mod_totals.get(mid, 0) + 1
            if c in md_by:
                mod_linked[mid] = mod_linked.get(mid, 0) + 1
    unlinked_mods = tuple(sorted(
        (mid, total) for mid, total in mod_totals.items() if mod_linked.get(mid, 0) == 0))

    linked_at: dict[str, list[Span]] = {}
    for ln in links:
        linked_at.setdefault(ln.mention.span.path, []).append(ln.mention.span)
    doc_paths = [p for p in sorted(files) if is_doc_path(p) and not _ignored(p, ignore_t)]
    secs = _sections_all(files, doc_paths)
    hit = sum(1 for s in secs if any(t.start <= s.end and s.start <= t.end
                                     for t in linked_at.get(s.path, ())))

    linked_paths = {c.path for c in md_by}
    doc_mods = _documented_forest_modules(code_entries, trees_by_mod, md_ms, linked_paths, mod_map)
    undoc_forest_mods = tuple(
        {"id": e["id"], "layer": e.get("layer", 0),
         "entry_points": list(e.get("entry_points") or ()),
         "owns": dict(e.get("owns") or {})}
        for e in code_entries if e["id"] not in doc_mods
    )
    linked_cmds = {c.qn for c in md_by if c.kind == "command"}
    undoc_eps = tuple(_documented_entrypoints(code_entries, md_ms, linked_cmds))

    return DocSyncReport(
        sha=sha,
        ignore=ignore_t,
        dead_tree_refs=dead_trees,
        dead_forest_refs=dead_forest,
        undocumented_cli=undoc_cli,
        undocumented_routes=undoc_routes,
        undocumented_exports=undoc_exports,
        unlinked_modules=unlinked_mods,
        undocumented_forest_modules=undoc_forest_mods,
        undocumented_entrypoints=undoc_eps,
        contracts_coverage=dict(sorted(cov.items())),
        sections_coverage={"total": len(secs), "linked": hit},
        forest_modules_total=len(code_entries),
    )


def run_doc_sync(report, repo: Path, sha: str | None,
                 cli_ignore: Sequence[str] = ()) -> DocSyncReport:
    """Entry point for `rco map --doc-sync`, using one facts scope and one Sources."""
    from rco.core import config
    from rco.store.facts import active as facts_active, scope as facts_scope
    if sha and facts_active() is None:
        with facts_scope():
            return run_doc_sync(report, repo, sha, cli_ignore)
    cfg = config.load(repo)
    ignore = (*cfg.docs_ignore, *cli_ignore)
    if not sha:
        return doc_sync(report.to_obj(), {}, "", (), {}, ignore)
    ents = [e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
    repo_paths = [e.path for e in ents]
    files = doc_files(repo, sha, flag_text=True)
    flag_files = files.subset(is_flag_text_path)
    return doc_sync(report.to_obj(), files, sha, repo_paths, flag_files, ignore)
