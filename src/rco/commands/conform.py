"""rco conform: code-to-model conformance from a declarative conformance.toml.

    rco conform [--base REV] [--protocol NAME] [--tier pr|release]
    rco conform check-ci [--manifest FILE]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Command, repo_of
from rco.conform.run import TIERS, run_cli
from rco.core.output import Exit


class ConformCommand(Command):
    name = "conform"
    help = "check code-to-model conformance from a declarative conformance.toml"
    default_format = "markdown"  # an agent reads the failures whole
    exit_note = ("a conformance failure, a tool error on an enforced protocol, a manifest weakening, "
                 "or a CI path filter that misses a watched file")

    def add_arguments(self, p: argparse.ArgumentParser) -> None:
        p.add_argument("action", nargs="?", choices=("check-ci",), default=None, metavar="check-ci",
                       help="check-ci: fail when the CI path filters miss a file the protocols watch")
        p.add_argument("--manifest", default="conformance.toml", metavar="FILE",
                       help="declarative manifest, relative to --repo (default: conformance.toml)")
        p.add_argument("--base", default=None, metavar="REV",
                       help="report manifest weakenings against this revision; in the pr tier, "
                            "run only protocols changed since it")
        p.add_argument("--protocol", default=None, metavar="NAME",
                       help="check only this protocol")
        p.add_argument("--tier", choices=TIERS, default="pr",
                       help="pr: changed protocols only, cached results reused (default); "
                            "release: every protocol, cache ignored; both search exhaustively")
        p.add_argument("--log", type=Path, default=None, metavar="FILE",
                       help="write the full run log to FILE (stdout lists failures only)")

    def run(self, args: argparse.Namespace) -> Exit:
        if args.action == "check-ci":
            from rco.conform.check_ci import run_cli as check_ci_cli
            return check_ci_cli(repo_of(args), args.manifest, args.format, args.out, args.log)
        return run_cli(repo_of(args), args.manifest, args.base, args.protocol,
                       args.format, args.out, args.log, args.tier)


CONFORM = ConformCommand().spec()
