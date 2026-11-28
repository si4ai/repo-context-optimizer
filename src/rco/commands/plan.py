"""rco plan: what each branch changes that another uses, in merge order."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import plan
    return emit(plan.plan(repo_of(args), [args.first, *args.rest], args.base), args.format, args.out)
