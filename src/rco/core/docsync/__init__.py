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

from rco.core.docsync.diff_scope import DiffScope
from rco.core.docsync.report import DocSyncReport
from rco.core.docsync.run import doc_sync, run_doc_sync

__all__ = ["DiffScope", "DocSyncReport", "doc_sync", "run_doc_sync"]
