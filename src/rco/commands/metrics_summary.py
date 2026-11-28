"""rco metrics summary: roll up many rco-metrics.json files."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics
    fmt = "json" if args.json else args.format
    return emit(metrics.summarize(list(map(Path, args.paths))), fmt, args.out)
