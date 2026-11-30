"""rco map: the module map for an agent, JSON by default (card 1388).

--list, --search and --get look nodes up in that same map (card 1391).
A plain read fills the store lazily: when a store exists and lacks the
commit's Trees, they are built from git and saved, then the sha index; it
never moves a pointer and never creates a store. --preload publishes a
commit (the work of `rco update`) and --clear empties the store (card 1403)."""
from __future__ import annotations

import argparse

from dataclasses import replace

from rco.commands.common import Command, repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.output import Exit, UsageError, emit, note


class MapCommand(Command):
    name = "map"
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
        k.add_argument("--preload", action="store_true",
                       help="publish the commit to the store and move the pointer "
                            "(creates the store; the work of `rco update`)")
        k.add_argument("--clear", action="store_true",
                       help="empty the store for this repo: Trees, index, prose and the "
                            "pointer (all pointers without --name); with --preload, clear first")
        k.add_argument("--name", default=None,
                       help="pointer name for --preload or --clear (default: main)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import maplookup, pack
        q = maplookup.query(args.list_key, args.search, args.get)
        if args.preload or args.clear:
            if q is not None or args.for_paths:
                raise UsageError("--preload and --clear take no --for, --list, --search or --get")
            return self._store_op(args)
        if args.name is not None:
            raise UsageError("--name goes with --preload or --clear")
        repo = repo_of(args)
        sha = resolve_sha(repo, args.sha)
        if sha is None:
            p = pack.empty_pack()
        else:
            from rco.core.config import open_store
            store = open_store(repo, create=False)  # map never creates a store
            if store is not None:
                _fill(repo, store, sha)
            # match untracked --for paths against the same snapshot pack() will use
            warn_unmatched_for(repo, pack.live_sha(repo, sha), args.for_paths)
            p = pack.pack(repo, sha, args.for_paths, store)
        set_event(pack.event_fields(p))
        report = pack.PackReport(p, " ".join(args.for_paths or ()))
        return emit(maplookup.answer(report, q), args.format, args.out)


    def _store_op(self, args: argparse.Namespace) -> Exit:
        from rco.core import update
        from rco.core.config import open_store
        from rco.core.forest_model import DEFAULT_POINTER
        repo = repo_of(args)
        cleared = False
        if args.clear:
            store = open_store(repo, create=False)
            if store is not None:
                store.clear(args.name)
                cleared = True
            if not args.preload:
                return emit(update.ClearReport(cleared, args.name), args.format, args.out)
        from rco.prose import drain_queue
        name = args.name or DEFAULT_POINTER
        store = open_store(repo, create=True)
        res = update.update(repo, store, args.sha, name)
        drain_queue(repo, store, name)  # mined prose, as `rco update` does
        if cleared:
            res = replace(res, notes=("cleared first", *res.notes))
        return emit(update.UpdateReport(res), args.format, args.out)


def _fill(repo, store, sha: str) -> None:
    """Lazy fill (card 1403); a cache that cannot be written leaves the map as built."""
    import sqlite3

    from rco.core import update
    from rco.store import StoreConflict
    try:
        update.fill(repo, store, sha)
    except (StoreConflict, OSError, sqlite3.Error) as e:
        note(f"store not filled: {e}")


MAP = MapCommand().spec()
