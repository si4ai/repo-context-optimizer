"""rco live: the map against captured real outputs."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core import build, gitread
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.ci import live
    repo = repo_of(args)
    sha = gitread.resolve(repo, args.sha)
    rep = live.live(build.build_map(repo, sha), args.schema, args.openapi, args.help_texts)
    return emit(rep, args.format, args.out)
