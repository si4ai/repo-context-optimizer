"""rco update: publish a commit to the store, then drain the prose queue."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.core import update
    from rco.core.config import open_store
    from rco.prose import drain_queue
    repo = repo_of(args)
    store = open_store(repo, create=True)
    res = update.update(repo, store, args.new, args.name)
    drain_queue(repo, store, args.name)  # mined prose: queue is not a separate CLI step
    return emit(update.UpdateReport(res), args.format, args.out)
