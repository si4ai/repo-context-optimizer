"""rco tree: the Map (Trees) of a commit."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Spec, repo_of, resolve_sha, warn_unmatched_for
from rco.core import build
from rco.core.model import Map
from rco.core.output import Exit, emit
from rco.core.render import MapReport


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="git repository (default: .)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown",
                   help="output format (default: markdown)")
    p.add_argument("--out", type=Path, default=None, help="write the report to FILE")


def _parser() -> argparse.ArgumentParser:
    t = argparse.ArgumentParser(prog="rco tree", add_help=False)
    t.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    t.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="PATH",
                   help="only the modules that own these paths")
    _common(t)
    return t


def run(args: argparse.Namespace) -> Exit:
    repo = repo_of(args)
    sha = resolve_sha(repo, args.sha)
    warn_unmatched_for(repo, sha, args.for_paths)
    if sha is None:
        return emit(MapReport(Map("HEAD", ())), args.format, args.out)
    return emit(MapReport(build.build_map(repo, sha, args.for_paths)), args.format, args.out)


TREE = Spec("tree", "print the Map (Trees) of a commit", _parser, run)
