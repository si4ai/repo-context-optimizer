"""rco update: publish a commit to the store, then drain the prose queue."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Spec, repo_of
from rco.core.output import Exit, emit


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="git repository (default: .)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown",
                   help="output format (default: markdown)")
    p.add_argument("--out", type=Path, default=None, help="write the report to FILE")


def _parser() -> argparse.ArgumentParser:
    u = argparse.ArgumentParser(prog="rco update", add_help=False)
    u.add_argument("new", nargs="?", default="HEAD", help="commit to publish (default: HEAD)")
    u.add_argument("--name", default="main", help="pointer name (default: main)")
    _common(u)
    return u


def run(args: argparse.Namespace) -> Exit:
    from rco.core import update
    from rco.core.config import open_store
    from rco.prose import drain_queue
    repo = repo_of(args)
    store = open_store(repo, create=True)
    res = update.update(repo, store, args.new, args.name)
    drain_queue(repo, store, args.name)  # mined prose: queue is not a separate CLI step
    return emit(update.UpdateReport(res), args.format, args.out)


UPDATE = Spec("update", "publish a commit to the store (rco.toml backend; default .rco/rco.db)", _parser, run)
