"""rco metrics check: exit 1 unless the metrics file is present and complete."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.core.output import Exit


def run(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics
    return metrics.check_file(Path(args.file))
