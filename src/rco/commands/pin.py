"""rco pin: pin the contract of files."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core import gitread
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import pin
    repo = repo_of(args)
    sha = gitread.resolve(repo, args.sha)
    return emit(pin.make_pin(repo, sha, args.for_paths), args.format, args.out)
