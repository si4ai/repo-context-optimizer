"""rco command line (tree-contract section 8): parse the arguments and route to rco.commands."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Sequence

from rco import __version__
from rco.commands import map as map_cmd, reports, tree
from rco.commands.common import Spec, take_event
from rco.core.output import Exit, UsageError


class _ParserError(UsageError):
    """An argparse usage error; its text already starts with the parser's prog."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse would exit 2 itself; keep it one path
        raise _ParserError(f"{self.prog}: {message}")


# the dispatch table: command (or "metrics SUBCOMMAND") -> its Spec; the order is the order of
# `rco --help`. A command's arguments and run live in its own commands/ file.
ROUTES: dict[str, Spec] = {
    "tree": tree.TREE, "diff": reports.DIFF, "tests": reports.TESTS,
    "init": reports.INIT, "verify": reports.VERIFY, "map": map_cmd.MAP,
    "baseline": reports.BASELINE, "merge-check": reports.MERGE_CHECK,
    "forest": reports.FOREST,
    "metrics bypass": reports.BYPASS, "metrics check": reports.CHECK_FILE,
}
# a folded or renamed command -> the command that does its work now; the old name is a usage
# error that names the new one (no alias).
RENAMED: dict[str, str] = {"update": "rco map --preload", "live": "rco verify",
                           "affected": "rco tests"}


def make_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="rco", description="Deterministic repo context for coding agents.")
    p.add_argument("--version", action="version", version=f"rco {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=_Parser)
    for name, spec in ROUTES.items():
        if " " not in name:
            sub.add_parser(name, help=spec.help, parents=[spec.parser()])
    metrics = sub.add_parser("metrics", help="token-efficiency metrics for pull requests")
    msub = metrics.add_subparsers(dest="metrics_cmd", required=True, parser_class=_Parser)
    for name, spec in ROUTES.items():
        if name.startswith("metrics "):
            msub.add_parser(name.removeprefix("metrics "), help=spec.help, parents=[spec.parser()])
    return p


def route(args: argparse.Namespace) -> Spec:
    """The Spec of the parsed command; argparse already refused an unknown one."""
    key = _event_cmd(args)
    if key not in ROUTES:
        raise UsageError(f"unknown command {args.cmd}")
    return ROUTES[key]


def run(args: argparse.Namespace) -> Exit:
    return route(args).run(args)


def _event_cmd(args: object | None) -> str | None:
    """The events-log command name: the subcommand, plus the metrics subcommand."""
    cmd = getattr(args, "cmd", None)
    if not cmd:
        return None
    sub = getattr(args, "metrics_cmd", None) if cmd == "metrics" else None
    return f"{cmd} {sub}" if sub else cmd


def _repo_from_argv(argv: Sequence[str] | None) -> Path:
    """--repo from argv when the parser did not return args (a usage error)."""
    av = list(argv) if argv is not None else sys.argv[1:]
    for i, a in enumerate(av):
        if a == "--repo" and i + 1 < len(av):
            return Path(av[i + 1])
        if a.startswith("--repo="):
            return Path(a.split("=", 1)[1])
    return Path(".")


def _refuse_renamed(argv: Sequence[str] | None) -> None:
    av = list(argv) if argv is not None else sys.argv[1:]
    if av and av[0] in RENAMED:
        raise UsageError(f"`rco {av[0]}` is gone; use `{RENAMED[av[0]]}`")


def main(argv: Sequence[str] | None = None) -> int:
    t0 = time.monotonic()
    start_wall = time.time()
    args = None
    code = int(Exit.INTERNAL)
    try:
        _refuse_renamed(argv)
        args = make_parser().parse_args(argv)
        code = int(run(args))
    except UsageError as e:
        text = str(e) if isinstance(e, _ParserError) else f"rco: {e}"
        print(text, file=sys.stderr)
        code = int(Exit.USAGE)
    except SystemExit as e:  # --help / --version: not a run, no event
        return int(e.code or 0)
    except Exception as e:  # noqa: BLE001 - the exit-3 contract
        if os.environ.get("RCO_DEBUG") == "1":
            raise
        print(f"rco: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        code = int(Exit.INTERNAL)
    cmd = _event_cmd(args)
    # a usage error (args is None) still logs, with cmd null, when .rco/ exists.
    if cmd is not None or args is None:
        from rco.measure import events
        if args is not None:
            repo = Path(getattr(args, "repo", "."))
            store_op = getattr(args, "preload", False) or getattr(args, "clear", False)
            reads = args.cmd == "map" and not store_op  # --preload/--clear read no map
            for_paths = (getattr(args, "for_paths", None) or []) if reads else None
        else:
            repo = _repo_from_argv(argv)
            for_paths = None
        events.record(repo, cmd, code, t0, start_wall, for_paths, take_event())
    return code
