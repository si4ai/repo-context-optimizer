"""rco metrics measure: write rco-metrics.json for one pull request."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit, note


def run(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics
    pack_text = metrics.read_pack(args.pack)
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo_of(args), args.base, args.head, args.pr,
                                pack_text, args.budget, count, name)
    if doc.get("pack_overrun"):
        note(f"pack used ~{doc.get('pack_used')} estimated tokens, "
             f"over the budget of {doc.get('pack_budget')}")
    metrics.announce_pack_budget(doc.get("pack_used"), int(doc["pack_budget"]))
    return emit(metrics.MetricsReport(doc), args.format, args.out)
