"""rco drift: contract drift from committed pins (a report, not a block)."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core import gitread
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import pin
    repo = repo_of(args)
    files = pin.pin_files(args.pins)
    sha = gitread.resolve(repo, args.at)
    return emit(pin.drift(repo, files, sha), args.format, args.out)
