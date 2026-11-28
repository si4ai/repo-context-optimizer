"""rco forest: the computed Forest of a commit."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of, resolve_sha
from rco.core.forest_model import Forest
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.core import forest
    sha = resolve_sha(repo_of(args), args.sha)
    if sha is None:
        return emit(forest.ForestReport(Forest("HEAD", ())), args.format, args.out)
    return emit(forest.ForestReport(forest.build_forest(repo_of(args), sha)), args.format, args.out)
