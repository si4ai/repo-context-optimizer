"""rco notice: other branches that use this PR's contract changes."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import triage
    return emit(triage.notice(repo_of(args), args.base, args.head, args.others), args.format, args.out)
