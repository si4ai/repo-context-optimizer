"""rco metrics measure: write rco-metrics.json for one pull request."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of
from rco.core.forest_model import DEFAULT_BUDGET
from rco.core.output import Exit, emit, note


class Measure(Command):
    name = "metrics measure"
    help = "write rco-metrics.json for one pull request"

    def add_arguments(self, mm: argparse.ArgumentParser) -> None:
        mm.add_argument("--base", required=True, help="base commit")
        mm.add_argument("--head", required=True, help="head commit")
        mm.add_argument("--pr", type=int, required=True, help="pull request number")
        mm.add_argument("--pack", default=None, help="rco pack markdown for the changed files")
        mm.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                        help=f"pack budget recorded in the file (default: {DEFAULT_BUDGET})")

    def run(self, args: argparse.Namespace) -> Exit:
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


MEASURE = Measure().spec()
