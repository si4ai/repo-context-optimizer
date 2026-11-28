"""rco affected: the tests that can see the changes between two commits."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import affected
    from rco.core import config
    repo = repo_of(args)
    ignore = (*config.load(repo).affected_ignore, *args.ignore)
    res = affected.affected(repo, args.base, args.head, args.snapshot, ignore)
    return emit(affected.AffectedReport(res, args.as_list), args.format, args.out)
