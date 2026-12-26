"""rco tree: the Map (Trees) of a commit."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of, resolve_sha, warn_unmatched_for
from rco.core import build
from rco.core.model import Map
from rco.core.output import Exit, emit
from rco.core.render import MapReport


class Tree(Command):
    name = "tree"
    help = "print the Map (Trees) of a commit"
    default_format = "markdown"  # an agent reads the tree whole

    def add_arguments(self, t: argparse.ArgumentParser) -> None:
        t.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        t.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="PATH",
                       help="only the modules that own these paths")

    def run(self, args: argparse.Namespace) -> Exit:
        repo = repo_of(args)
        sha = resolve_sha(repo, args.sha)
        warn_unmatched_for(repo, sha, args.for_paths)
        if sha is None:
            return emit(MapReport(Map("HEAD", ())), args.format, args.out)
        return emit(MapReport(build.build_map(repo, sha, args.for_paths)), args.format, args.out)


TREE = Tree().spec()
