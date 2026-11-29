"""rco pack: the module map for an agent within a token budget."""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Spec, repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.forest_model import DEFAULT_BUDGET
from rco.core.output import Exit, emit, note


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="git repository (default: .)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown",
                   help="output format (default: markdown)")
    p.add_argument("--out", type=Path, default=None, help="write the report to FILE")


def _parser() -> argparse.ArgumentParser:
    k = argparse.ArgumentParser(prog="rco pack", add_help=False)
    k.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    k.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="FILE",
                   help="paths whose imported files get outlined, plus one module hop")
    k.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                   help=f"tokens, o200k or characters / 3.5 (default: {DEFAULT_BUDGET})")
    _common(k)
    return k


def run(args: argparse.Namespace) -> Exit:
    from rco.core import pack
    repo = repo_of(args)
    sha = resolve_sha(repo, args.sha)
    if sha is None:
        p = pack.empty_pack(args.budget)
    else:
        from rco.core.config import open_store
        store = open_store(repo, create=False)  # read only: pack never creates a store
        # match untracked --for paths against the same snapshot pack() will use
        warn_unmatched_for(repo, pack.live_sha(repo, sha), args.for_paths)
        p = pack.pack(repo, sha, args.for_paths, args.budget, store)
    if p.used > p.budget:
        note(f"pack used ~{p.used} tokens, over the budget of {p.budget}")
    set_event(pack.event_fields(p))
    return emit(pack.PackReport(p, " ".join(args.for_paths or ())), args.format, args.out)


PACK = Spec("pack", "module map for an agent; with --for, the nearby modules "
                    "and the signatures of the files they import, within a token budget", _parser, run)
