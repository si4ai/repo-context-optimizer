"""rco command line (tree-contract section 8): parse the arguments and route to rco.commands."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Sequence

from rco import __version__
from rco.commands import (affected, drift, forest, live, metrics_bypass, metrics_check,
                          metrics_measure, metrics_summary, notice, pack, pin, plan, replay,
                          tree, triage, update)
from rco.commands import check as check_cmd
from rco.commands import diff as diff_cmd
from rco.commands import init as init_cmd
from rco.commands.common import Command, take_event
from rco.core.forest_model import DEFAULT_BUDGET
from rco.core.output import Exit, UsageError


class _ParserError(UsageError):
    """An argparse usage error; its text already starts with the parser's prog."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse would exit 2 itself; keep it one path
        raise _ParserError(f"{self.prog}: {message}")


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="git repository (default: .)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown",
                   help="output format (default: markdown)")
    p.add_argument("--out", type=Path, default=None, help="write the report to FILE")


def make_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="rco", description="Deterministic repo context for coding agents.")
    p.add_argument("--version", action="version", version=f"rco {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=_Parser)

    t = sub.add_parser("tree", help="print the Map (Trees) of a commit")
    t.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    t.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="PATH",
                   help="only the modules that own these paths")
    _common(t)

    c = sub.add_parser("check", help="check a map or forest against the code at a commit")
    c.add_argument("map", nargs="?", default=None,
                   help="map JSON (rco tree --format json) or forest JSON (rco forest --format json)")
    c.add_argument("sha", nargs="?", default=None, help="commit (default: the map's sha)")
    c.add_argument("--selftest", action="store_true", help="run the planted-drift self-test")
    _common(c)

    d = sub.add_parser("diff", help="contract changes between two commits")
    d.add_argument("base", nargs="?", default=None,
                   help="base commit (default: merge-base of the default branch and HEAD)")
    d.add_argument("head", nargs="?", default=None, help="head commit (default: HEAD)")
    snap = d.add_mutually_exclusive_group()
    snap.add_argument("--staged", dest="snapshot", action="store_const", const="staged",
                      help="HEAD is the index; BASE defaults to HEAD")
    snap.add_argument("--worktree", dest="snapshot", action="store_const", const="worktree",
                      help="HEAD is the working tree (tracked and untracked, not ignored); "
                           "BASE defaults to HEAD")
    _common(d)

    a = sub.add_parser("affected", help="tests that can see the changes between two commits")
    a.add_argument("base", nargs="?", default=None,
                   help="base commit (default: merge-base of the default branch and HEAD)")
    a.add_argument("head", nargs="?", default=None, help="head commit (default: HEAD)")
    snap = a.add_mutually_exclusive_group()
    snap.add_argument("--staged", dest="snapshot", action="store_const", const="staged",
                      help="HEAD is the index; BASE defaults to HEAD")
    snap.add_argument("--worktree", dest="snapshot", action="store_const", const="worktree",
                      help="HEAD is the working tree; BASE defaults to HEAD")
    a.add_argument("--ignore", action="append", default=[], metavar="GLOB",
                   help="changed paths no test reads (repeatable)")
    a.add_argument("--list", dest="as_list", action="store_true",
                   help="print only test paths, one per line (every test when run_all)")
    _common(a)

    i = sub.add_parser("init", help="set up rco.toml, a CI report job and (with --hooks) a hook")
    i.add_argument("--hooks", action="store_true", help="also install a post-merge hook")
    i.add_argument("--remove-hooks", action="store_true", help="remove rco's post-merge hook")
    i.add_argument("--no-config", dest="config", action="store_false", help="skip rco.toml")
    i.add_argument("--no-ci", dest="ci", action="store_false", help="skip the CI workflow")
    i.add_argument("--metrics", action="store_true",
                   help="also write and upload rco-metrics.json on pull requests")
    i.add_argument("--agents", action="store_true",
                   help="write the rco pack pointer into agent instruction files")
    _common(i)

    lv = sub.add_parser("live", help="check the map against captured real outputs")
    lv.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    lv.add_argument("--schema", metavar="FILE", help="a SQL schema dump")
    lv.add_argument("--openapi", metavar="FILE", help="an OpenAPI or Swagger JSON document")
    lv.add_argument("--help-text", dest="help_texts", action="append", default=[],
                    metavar="CMD=FILE", help="a captured `CMD --help` (repeatable)")
    _common(lv)

    u = sub.add_parser("update", help="publish a commit to the store (rco.toml backend; default .rco/rco.db)")
    u.add_argument("new", nargs="?", default="HEAD", help="commit to publish (default: HEAD)")
    u.add_argument("--name", default="main", help="pointer name (default: main)")
    _common(u)

    k = sub.add_parser("pack", help="module map for an agent; with --for, the nearby modules "
                                   "and the signatures of the files they import, within a token budget")
    k.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    k.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="FILE",
                   help="paths whose imported files get outlined, plus one module hop")
    k.add_argument("--budget", type=int, default=DEFAULT_BUDGET, help=f"tokens, o200k or characters / 3.5 (default: {DEFAULT_BUDGET})")
    _common(k)

    rp = sub.add_parser("replay", help="estimate rco's saving on this repo's last code commits")
    rp.add_argument("--last", type=int, default=None,
                    help="code commits to replay (default: 10, or all with --since)")
    rp.add_argument("--since", default=None, metavar="DATE",
                    help="only commits since DATE (YYYY-MM-DD means midnight local time)")
    rp.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                    help=f"pack budget, o200k or characters / 3.5 (default: {DEFAULT_BUDGET})")
    rp.add_argument("--max-files", type=int, default=50,
                    help="skip commits that change more code files than this (default: 50)")
    _common(rp)

    r = sub.add_parser("triage", help="hint per branch: clean or a structural brief (never rebases)")
    r.add_argument("branches", nargs="+", metavar="BRANCH",
                   help="branch to hint about (at least one)")
    r.add_argument("--onto", default=None, help="target ref (default: the default branch)")
    _common(r)

    n = sub.add_parser("notice", help="cross-PR contract notice: other branches using this PR's changes")
    n.add_argument("others", nargs="+", metavar="BRANCH",
                   help="other branch to compare (at least one)")
    n.add_argument("--base", default=None, help="this PR's base (default: merge-base)")
    n.add_argument("--head", default=None, help="this PR's head (default: HEAD)")
    _common(n)

    pl = sub.add_parser("plan", help="merge plan: what each branch changes that another uses")
    pl.add_argument("first", metavar="BRANCH", help="a branch to compare")
    pl.add_argument("rest", nargs="+", metavar="BRANCH",
                    help="more branches (at least one more; two or more in total)")
    pl.add_argument("--base", default=None,
                    help="compare every pair against this commit "
                         "(default: each pair's own merge-base)")
    _common(pl)

    f = sub.add_parser("forest", help="print the computed Forest of a commit")
    f.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    _common(f)

    pn = sub.add_parser("pin", help="pin the contract of files (commit it as the intended contract)")
    pn.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    pn.add_argument("--for", dest="for_paths", nargs="+", required=True, metavar="FILE")
    _common(pn)

    dr = sub.add_parser("drift", help="contract drift from committed pins (a report, not a block)")
    dr.add_argument("pins", nargs="+", type=Path, metavar="PIN", help="pin file or directory of *.json pins")
    dr.add_argument("--at", default="HEAD", help="commit to check (default: HEAD)")
    _common(dr)

    m = sub.add_parser("metrics", help="token-efficiency metrics for pull requests")
    ms = m.add_subparsers(dest="metrics_cmd", required=True, parser_class=_Parser)
    sm = ms.add_parser("summary", help="roll up many rco-metrics.json files")
    sm.add_argument("paths", nargs="+", metavar="PATH",
                    help="rco-metrics.json file or a directory of them")
    sm.add_argument("--json", action="store_true", help="same as --format json")
    _common(sm)
    mm = ms.add_parser("measure", help="write rco-metrics.json for one pull request")
    mm.add_argument("--base", required=True, help="base commit")
    mm.add_argument("--head", required=True, help="head commit")
    mm.add_argument("--pr", type=int, required=True, help="pull request number")
    mm.add_argument("--pack", default=None, help="rco pack markdown for the changed files")
    mm.add_argument("--budget", type=int, default=DEFAULT_BUDGET, help=f"pack budget recorded in the file (default: {DEFAULT_BUDGET})")
    _common(mm)
    bp = ms.add_parser("bypass", help="code commits with no rco pack run before them")
    bp.add_argument("--base", default=None, help="check BASE..HEAD (default: the last --days days)")
    bp.add_argument("--days", type=int, default=None, help="look back this many days when no --base (default: 14)")
    bp.add_argument("--window-min", type=int, default=240, help="a pack run covers a commit made within this many minutes after it (default: 240)")
    bp.add_argument("--events", type=Path, default=None, help="events file (default: .rco/events.jsonl)")
    bp.add_argument("--strict", action="store_true", help="exit 1 when any code commit is uncovered")
    _common(bp)
    ck = ms.add_parser("check", help="exit 1 unless the metrics file is present and complete")
    ck.add_argument("file", help="rco-metrics.json to check")
    return p



# command -> its run (rco.commands); metrics routes by its subcommand
COMMANDS: dict[str, Command] = {
    "affected": affected.run, "check": check_cmd.run, "diff": diff_cmd.run, "drift": drift.run,
    "forest": forest.run, "init": init_cmd.run, "live": live.run, "notice": notice.run,
    "pack": pack.run, "pin": pin.run, "plan": plan.run, "replay": replay.run,
    "tree": tree.run, "triage": triage.run, "update": update.run,
}
METRICS: dict[str, Command] = {
    "bypass": metrics_bypass.run, "check": metrics_check.run,
    "measure": metrics_measure.run, "summary": metrics_summary.run,
}


def route(args: argparse.Namespace) -> Command:
    """The run for the parsed command; argparse already refused an unknown one."""
    table = METRICS if args.cmd == "metrics" else COMMANDS
    key = args.metrics_cmd if args.cmd == "metrics" else args.cmd
    if key not in table:
        raise UsageError(f"unknown command {args.cmd}")
    return table[key]


def run(args: argparse.Namespace) -> Exit:
    return route(args)(args)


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


def main(argv: Sequence[str] | None = None) -> int:
    t0 = time.monotonic()
    start_wall = time.time()
    args = None
    code = int(Exit.INTERNAL)
    try:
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
            for_paths = (getattr(args, "for_paths", None) or []) if args.cmd == "pack" else None
        else:
            repo = _repo_from_argv(argv)
            for_paths = None
        events.record(repo, cmd, code, t0, start_wall, for_paths, take_event())
    return code
