"""DocSyncReport: the rco.docsync/1 JSON and Markdown rendering and exit code."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from rco.core.doclinks import Contract, Span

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
