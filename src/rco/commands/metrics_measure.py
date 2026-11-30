"""rco metrics measure: write rco-metrics.json for one pull request."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of
from rco.core.output import Exit, emit


class Measure(Command):
    name = "metrics measure"
    help = "write rco-metrics.json for one pull request"

    def add_arguments(self, mm: argparse.ArgumentParser) -> None:
        mm.add_argument("--base", required=True, help="base commit")
        mm.add_argument("--head", required=True, help="head commit")
        mm.add_argument("--pr", type=int, required=True, help="pull request number")
        mm.add_argument("--map", dest="map_file", default=None, metavar="FILE",
                        help="rco map JSON for the changed files")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.measure import metrics
        map_text = metrics.read_map(args.map_file)
        name, count = metrics.counter()
        doc = metrics.write_metrics(repo_of(args), args.base, args.head, args.pr,
                                    map_text, count, name)
        return emit(metrics.MetricsReport(doc), args.format, args.out)


MEASURE = Measure().spec()
