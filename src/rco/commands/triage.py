"""rco triage: a hint per branch, clean or a structural brief."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import triage
    return emit(triage.triage(repo_of(args), args.branches, args.onto), args.format, args.out)
