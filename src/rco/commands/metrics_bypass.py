"""rco metrics bypass: code commits with no rco pack run before them."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, emit


def run(args: argparse.Namespace) -> Exit:
    from rco.core.config import worktree_top
    from rco.measure import bypass, events
    repo = repo_of(args)
    bypass.check_window(args.base, args.days, args.window_min)
    path = args.events or worktree_top(repo) / events.EVENTS_RELPATH
    found, bad = bypass.read_events(path)
    commits = bypass.code_commits(repo, args.base, args.days or 14)
    rep = bypass.bypass(repo, found, commits, args.window_min * 60, bad, args.strict)
    return emit(rep, args.format, args.out)
