"""rco map: the module map for an agent, JSON by default (card 1388)."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.output import Exit, emit


class MapCommand(Command):
    name = "map"
    default_format = "json"  # card 1388: JSON is the default for map only
    help = ("module map for an agent, as JSON; with --for, the nearby modules "
            "and the signatures of the files they import")

    def add_arguments(self, k: argparse.ArgumentParser) -> None:
        k.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        k.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="FILE",
                       help="paths whose imported files get outlined, plus one module hop")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import pack
        repo = repo_of(args)
        sha = resolve_sha(repo, args.sha)
        if sha is None:
            p = pack.empty_pack()
        else:
            from rco.core.config import open_store
            store = open_store(repo, create=False)  # read only: map never creates a store
            # match untracked --for paths against the same snapshot pack() will use
            warn_unmatched_for(repo, pack.live_sha(repo, sha), args.for_paths)
            p = pack.pack(repo, sha, args.for_paths, store)
        set_event(pack.event_fields(p))
        return emit(pack.PackReport(p, " ".join(args.for_paths or ())), args.format, args.out)


MAP = MapCommand().spec()
