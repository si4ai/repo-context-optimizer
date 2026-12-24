"""Diff scoping for --diff [BASE]."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rco.core import gitread
from rco.core.doclinks import Span, is_doc_path
from rco.core.output import UsageError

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
