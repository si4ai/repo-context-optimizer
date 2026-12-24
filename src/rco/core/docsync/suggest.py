"""Pick the best existing doc file for a Code -> Docs finding."""
from __future__ import annotations

from collections import Counter
from typing import Mapping, Sequence

from rco.core.doclinks import Link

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
