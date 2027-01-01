"""rco conform: check code-to-model conformance from a declarative conformance.toml."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Command, repo_of
from rco.conform.run import run_cli
from rco.core.output import Exit


class ConformCommand(Command):
    name = "conform"
    help = "check code-to-model conformance from a declarative conformance.toml"
    default_format = "markdown"  # an agent reads the failures whole
    exit_note = "a conformance failure, a tool error on an enforced protocol, or a manifest weakening"

    def add_arguments(self, p: argparse.ArgumentParser) -> None:
        p.add_argument("--manifest", default="conformance.toml", metavar="FILE",
                       help="declarative manifest, relative to --repo (default: conformance.toml)")
        p.add_argument("--base", default=None, metavar="REV",
                       help="report manifest weakenings against this revision")
        p.add_argument("--protocol", default=None, metavar="NAME",
                       help="check only this protocol")
        p.add_argument("--log", type=Path, default=None, metavar="FILE",
                       help="write the full run log to FILE (stdout lists failures only)")

    def run(self, args: argparse.Namespace) -> Exit:
        return run_cli(repo_of(args), args.manifest, args.base, args.protocol,
                       args.format, args.out, args.log)


CONFORM = ConformCommand().spec()
