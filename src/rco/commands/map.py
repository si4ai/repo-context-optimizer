"""rco map: the module map for an agent, JSON by default (card 1388).

--list, --search and --get look nodes up in that same map (card 1391)."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.output import Exit, UsageError, emit


class MapCommand(Command):
    name = "map"
    default_format = "json"  # card 1388: JSON is the default for map only
    help = ("module map for an agent, as JSON; with --for, the nearby modules "
            "and the signatures of the files they import")

    def add_arguments(self, k: argparse.ArgumentParser) -> None:
        k.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        k.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="FILE",
                       help="paths whose imported files get outlined, plus one module hop")
        k.add_argument("--list", dest="list_key", nargs="?", const="", default=None,
                       metavar="KIND|PATH",
                       help="list the map's nodes as a JSON list; a kind or a path filters it")
        k.add_argument("--search", default=None, metavar="REGEX",
                       help="list the nodes whose name matches REGEX")
        k.add_argument("--get", default=None, metavar="NAME",
                       help="list the nodes named NAME (always a list: names collide)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import pack
        asked = [a for a in (args.list_key, args.search, args.get) if a is not None]
        if len(asked) > 1:
            raise UsageError("use one of --list, --search or --get")
        if args.search is not None:
            from rco.core.maplookup import name_regex
            name_regex(args.search)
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
        report = pack.PackReport(p, " ".join(args.for_paths or ()))
        if asked:
            from rco.core import maplookup
            obj = report.to_obj()
            if args.list_key is not None:
                found = maplookup.list_nodes(obj, args.list_key)
            elif args.search is not None:
                found = maplookup.search(obj, args.search)
            else:
                found = maplookup.get(obj, args.get)
            return emit(maplookup.LookupReport(tuple(found), report.exit_code()), args.format, args.out)
        return emit(report, args.format, args.out)


MAP = MapCommand().spec()
