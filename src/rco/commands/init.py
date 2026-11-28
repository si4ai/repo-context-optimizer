"""rco init: rco.toml, the CI report job, hooks and agent pointers."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of
from rco.core.output import Exit, UsageError, emit


def run(args: argparse.Namespace) -> Exit:
    from rco import init
    if args.hooks and args.remove_hooks:
        raise UsageError("init takes --hooks or --remove-hooks, not both")
    if args.metrics and not args.ci:
        raise UsageError("init --metrics needs the CI workflow (omit --no-ci)")
    rep = init.init(repo_of(args), args.config, args.ci, args.hooks, args.remove_hooks,
                    args.metrics, args.agents)
    return emit(rep, args.format, args.out)
