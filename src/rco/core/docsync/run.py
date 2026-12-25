"""doc_sync orchestration and the run_doc_sync entry point for rco map --doc-sync."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping, Sequence

from rco.core import gitread
from rco.core.doclinks import (
    Contract,
    Index,
    Span,
    _LINKED_KINDS,
    _fixture,
    _public,
    _sections_all,
    contracts_of_map,
    doc_files,
    doc_mentions,
    flag_mentions,
    is_doc_path,
    is_flag_text_path,
    modules_of_map,
    spans_by_contract,
)
from rco.registry import lang_of

from rco.core.docsync.chunks import _scan_markdown_chunks
from rco.core.docsync.cli_refs import _dead_cli_refs
from rco.core.docsync.constants import _SKIP_FOREST_PARTS
from rco.core.docsync.diff_scope import (
    DiffScope,
    _build_diff_scope,
    _module_deleted,
    _resolve_diff_base,
    _span_in_added,
    _token_in_removed_code,
)
from rco.core.docsync.forest_refs import (
    _dead_forest_refs,
    _documented_entrypoints,
    _documented_forest_modules,
    _truncated_path_spans,
)
from rco.core.docsync.paths import _ignored, _is_code_forest_module, _repo_dirs
from rco.core.docsync.report import DocSyncReport
from rco.core.docsync.suggest import _DocSuggester
from rco.core.docsync.symbols import _build_symbol_table, _dead_bare_removed_refs, _dead_symbol_refs

# aggregate export-list nodes written by the TS/JS/SFC and Rust extractors
_BARREL_EXPORT_NAMES = frozenset({"exports", "pub use"})



def _reexport_alias_targets(pairs) -> set:
    """Alias contracts whose target name is declared by a non-alias node in the map."""
    import re
    defined: set[str] = set()
    aliases = []
    for n, c in pairs:
        attrs = dict(c.attrs)
        if c.kind != "class":
            if c.kind in ("function", "constant"):
                defined.add(c.qn.rsplit(".", 1)[-1])
            continue
        if attrs.get("kind") == "alias":
            aliases.append((n, c))
        else:
            defined.add(c.qn.rsplit(".", 1)[-1])
    out = set()
    for n, c in aliases:
        sig = str(n.get("sig") or "")
        m = re.search(r"=\s*([A-Za-z_][\w.:]*)", sig)
        if not m:
            continue
        target = re.split(r"::|\.", m.group(1))[-1]
        if target in defined:
            out.add(c)
    return out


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

    # re-export aliases: a type alias (`type Engine = sub.Engine` in Go, `using Engine = ...`
    # in C and C++, `Engine = ...` aliases in Python) names a type defined elsewhere.
    # Precision-biased: an alias whose target name is defined by a non-alias declaration in
    # the tree is a re-export, so it is not counted as a public contract of its own module
    # (a barrel of aliases would otherwise be reported as a module with no doc links).
    # an alias whose target is not found stays counted, so a real undocumented alias is
    # still reported.
    alias_targets = _reexport_alias_targets(pairs)
    pub = sorted({c for c in cs if _public(c) and not _ignored(c.path, ignore_t)
                  and c not in alias_targets},
                 key=lambda c: (c.path, c.kind, c.qn))
    fl = [c for c in cs if c.kind == "flag" and not _fixture(c.path) and not _ignored(c.path, ignore_t)]
    fm = tuple(flag_mentions(fl, flag_files or {}))
    named = {c for c, hits in fm if hits and dict(c.attrs).get("decl") == "name_long"}
    undoc_cli_list = [c for c in pub if c.kind in ("command", "flag")
                      and c not in by and c not in named]
    undoc_routes_list = [c for c in pub if c.kind == "route" and c not in by]
    # barrel re-export lists are one aggregate node per file, named `exports` (TS/JS/SFC
    # export lists and re-exports) or `pub use` (Rust), not a named symbol a doc would
    # mention, so they are never linked and only add noise. Precision-biased: doc-sync
    # drops these aggregate nodes rather than report exports no doc can name; the
    # re-exported symbols are still checked where they are defined.
    undoc_exports_list = sorted(
        {c for _, c in pairs if c.kind == "export" and _public(c)
         and c.qn not in _BARREL_EXPORT_NAMES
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
                or _token_in_removed_code(
                    n.rstrip("()").replace("::", ".").replace("#", ".").rsplit(".", 1)[-1],
                    diff_scope,
                ))
        ]
        seen_dead = {(n.rstrip("()"), s) for n, _, s in dead_syms_list} | dead_mod_keys
        for item in _dead_bare_removed_refs(chunks, sym_table, diff_scope):
            if (item[0].rstrip("()"), item[2]) not in seen_dead:
                dead_syms_list.append(item)
        dead_syms_list.sort(key=lambda d: (d[2], d[0], d[1]))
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
