"""rco diff: contract changes between two commits."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core import diff
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    return emit(diff.diff(repo_of(args), args.base, args.head, args.snapshot), args.format, args.out)
