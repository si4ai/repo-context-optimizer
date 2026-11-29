"""rco check: a claimed map or forest against the code at a commit."""
from __future__ import annotations

import argparse

from rco.ci import check
from rco.commands.common import Command, repo_of
from rco.core import gitread
from rco.core.forest_model import Forest
from rco.core.output import Exit, UsageError, emit


class Check(Command):
    name = "check"
    help = "check a map or forest against the code at a commit"

    def add_arguments(self, c: argparse.ArgumentParser) -> None:
        c.add_argument("map", nargs="?", default=None,
                       help="map JSON (rco tree --format json) or forest JSON (rco forest --format json)")
        c.add_argument("sha", nargs="?", default=None, help="commit (default: the map's sha)")
        c.add_argument("--selftest", action="store_true", help="run the planted-drift self-test")

    def run(self, args: argparse.Namespace) -> Exit:
        repo = repo_of(args)
        if args.selftest:
            return emit(check.selftest(), args.format, args.out)
        if args.map is None:
            raise UsageError("check needs MAP or FOREST or --selftest")
        claim = check.read_claim(args.map)
        sha = gitread.resolve(repo, args.sha or claim.sha)
        if isinstance(claim, Forest):
            return emit(check.check(repo, sha, claimed_forest=claim), args.format, args.out)
        from rco.core.config import open_store
        store = open_store(repo, create=False)  # read only: check never creates a store
        return emit(check.check(repo, sha, claim, store), args.format, args.out)


CHECK = Check().spec()
