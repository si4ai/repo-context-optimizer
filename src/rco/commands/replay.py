"""rco replay: estimate rco's saving on this repo's last code commits."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics, replay
    name, count = metrics.counter()
    last = args.last if args.last is not None or args.since else 10
    return emit(replay.replay(repo_of(args), last, args.budget, args.max_files, count, name,
                              since=args.since),
                args.format, args.out)
