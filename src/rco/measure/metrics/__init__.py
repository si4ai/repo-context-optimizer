"""Token-efficiency metrics for one pull request, and a roll-up over many.

One file per pull request, rco-metrics.json, compares what an agent would
read without rco (every changed file at the head, plus the in-repo files
those import, one hop, plus the files that import a changed file whose
public signature changed) with what it reads with rco (the `rco map --for
CHANGED` JSON plus the changed files, the files the agent still opens).
A skipped map is a tie. Both sides are counted in bytes and in tokens of one
tokenizer. The with/without definition is shared with `rco replay` in
`rco.measure.meter.read_set` (cards 1351 and 1359). The file schema is an integer 1, the same document the-mill
already uploads, so a roll-up can mix sources.

    metrics.write_metrics(...) writes one rco-metrics.json file.
    metrics.summarize(paths) rolls many of those files up.
    metrics.check(doc) reports missing or wrong-typed fields on a
    rco.baseline/1 document.
"""
from __future__ import annotations

from rco.measure.metrics.pr import (
    ContractReader,
    FIELDS,
    METRICS_NAME,
    SCHEMA,
    SIDE_FIELDS,
    TOKENIZER,
    _interface_paths,
    _is_code,
    _regular,
    counter,
    estimate,
    measure,
    write_metrics,
)
from rco.measure.metrics.summary import (
    SCHEMA_SUMMARY,
    SummaryReport,
    _collect,
    _fmt_pr,
    _fmt_ratio,
    _key,
    _pr_ref,
    _ratio,
    _saved,
    summarize,
)
from rco.measure.metrics.validate import (
    _check_baseline,
    _check_schema1,
    check,
    load_file,
)

__all__ = [
    "ContractReader",
    "FIELDS",
    "METRICS_NAME",
    "SCHEMA",
    "SCHEMA_SUMMARY",
    "SIDE_FIELDS",
    "SummaryReport",
    "TOKENIZER",
    "check",
    "counter",
    "estimate",
    "load_file",
    "measure",
    "summarize",
    "write_metrics",
]
