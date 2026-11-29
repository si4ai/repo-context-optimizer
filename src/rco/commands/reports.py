"""The commands that build one report from one call: arguments and run side by side.

Each command is a parser function and a run of a few lines; the work is in
rco.core, rco.ci, rco.measure or rco.init. A command with logic of its own
has its own file (pack, check, tree, update, metrics_measure).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Spec, repo_of, resolve_sha
from rco.core import gitread
from rco.core.forest_model import DEFAULT_BUDGET, Forest
from rco.core.output import Exit, UsageError, emit


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="git repository (default: .)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown",
                   help="output format (default: markdown)")
    p.add_argument("--out", type=Path, default=None, help="write the report to FILE")


# ------------------------------------------------------------------ diff, affected

def _diff_parser() -> argparse.ArgumentParser:
    d = argparse.ArgumentParser(prog="rco diff", add_help=False)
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
    return d


def _diff(args: argparse.Namespace) -> Exit:
    from rco.core import diff
    return emit(diff.diff(repo_of(args), args.base, args.head, args.snapshot), args.format, args.out)


def _affected_parser() -> argparse.ArgumentParser:
    a = argparse.ArgumentParser(prog="rco affected", add_help=False)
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
    return a


def _affected(args: argparse.Namespace) -> Exit:
    from rco.ci import affected
    from rco.core import config
    repo = repo_of(args)
    ignore = (*config.load(repo).affected_ignore, *args.ignore)
    res = affected.affected(repo, args.base, args.head, args.snapshot, ignore)
    return emit(affected.AffectedReport(res, args.as_list), args.format, args.out)


# ------------------------------------------------------------------ init, live, replay

def _init_parser() -> argparse.ArgumentParser:
    i = argparse.ArgumentParser(prog="rco init", add_help=False)
    i.add_argument("--hooks", action="store_true", help="also install a post-merge hook")
    i.add_argument("--remove-hooks", action="store_true", help="remove rco's post-merge hook")
    i.add_argument("--no-config", dest="config", action="store_false", help="skip rco.toml")
    i.add_argument("--no-ci", dest="ci", action="store_false", help="skip the CI workflow")
    i.add_argument("--metrics", action="store_true",
                   help="also write and upload rco-metrics.json on pull requests")
    i.add_argument("--agents", action="store_true",
                   help="write the rco pack pointer into agent instruction files")
    _common(i)
    return i


def _init(args: argparse.Namespace) -> Exit:
    from rco import init
    if args.hooks and args.remove_hooks:
        raise UsageError("init takes --hooks or --remove-hooks, not both")
    if args.metrics and not args.ci:
        raise UsageError("init --metrics needs the CI workflow (omit --no-ci)")
    rep = init.init(repo_of(args), args.config, args.ci, args.hooks, args.remove_hooks,
                    args.metrics, args.agents)
    return emit(rep, args.format, args.out)


def _live_parser() -> argparse.ArgumentParser:
    lv = argparse.ArgumentParser(prog="rco live", add_help=False)
    lv.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    lv.add_argument("--schema", metavar="FILE", help="a SQL schema dump")
    lv.add_argument("--openapi", metavar="FILE", help="an OpenAPI or Swagger JSON document")
    lv.add_argument("--help-text", dest="help_texts", action="append", default=[],
                    metavar="CMD=FILE", help="a captured `CMD --help` (repeatable)")
    _common(lv)
    return lv


def _live(args: argparse.Namespace) -> Exit:
    from rco.ci import live
    from rco.core import build
    repo = repo_of(args)
    sha = gitread.resolve(repo, args.sha)
    rep = live.live(build.build_map(repo, sha), args.schema, args.openapi, args.help_texts)
    return emit(rep, args.format, args.out)


def _replay_parser() -> argparse.ArgumentParser:
    rp = argparse.ArgumentParser(prog="rco replay", add_help=False)
    rp.add_argument("--last", type=int, default=None,
                    help="code commits to replay (default: 10, or all with --since)")
    rp.add_argument("--since", default=None, metavar="DATE",
                    help="only commits since DATE (YYYY-MM-DD means midnight local time)")
    rp.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                    help=f"pack budget, o200k or characters / 3.5 (default: {DEFAULT_BUDGET})")
    rp.add_argument("--max-files", type=int, default=50,
                    help="skip commits that change more code files than this (default: 50)")
    _common(rp)
    return rp


def _replay(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics, replay
    name, count = metrics.counter()
    last = args.last if args.last is not None or args.since else 10
    return emit(replay.replay(repo_of(args), last, args.budget, args.max_files, count, name,
                              since=args.since),
                args.format, args.out)


# ------------------------------------------------------------------ branches: triage, notice, plan

def _triage_parser() -> argparse.ArgumentParser:
    r = argparse.ArgumentParser(prog="rco triage", add_help=False)
    r.add_argument("branches", nargs="+", metavar="BRANCH",
                   help="branch to hint about (at least one)")
    r.add_argument("--onto", default=None, help="target ref (default: the default branch)")
    _common(r)
    return r


def _triage(args: argparse.Namespace) -> Exit:
    from rco.ci import triage
    return emit(triage.triage(repo_of(args), args.branches, args.onto), args.format, args.out)


def _notice_parser() -> argparse.ArgumentParser:
    n = argparse.ArgumentParser(prog="rco notice", add_help=False)
    n.add_argument("others", nargs="+", metavar="BRANCH",
                   help="other branch to compare (at least one)")
    n.add_argument("--base", default=None, help="this PR's base (default: merge-base)")
    n.add_argument("--head", default=None, help="this PR's head (default: HEAD)")
    _common(n)
    return n


def _notice(args: argparse.Namespace) -> Exit:
    from rco.ci import triage
    return emit(triage.notice(repo_of(args), args.base, args.head, args.others), args.format, args.out)


def _plan_parser() -> argparse.ArgumentParser:
    pl = argparse.ArgumentParser(prog="rco plan", add_help=False)
    pl.add_argument("first", metavar="BRANCH", help="a branch to compare")
    pl.add_argument("rest", nargs="+", metavar="BRANCH",
                    help="more branches (at least one more; two or more in total)")
    pl.add_argument("--base", default=None,
                    help="compare every pair against this commit "
                         "(default: each pair's own merge-base)")
    _common(pl)
    return pl


def _plan(args: argparse.Namespace) -> Exit:
    from rco.ci import plan
    return emit(plan.plan(repo_of(args), [args.first, *args.rest], args.base), args.format, args.out)


# ------------------------------------------------------------------ forest, pin, drift

def _forest_parser() -> argparse.ArgumentParser:
    f = argparse.ArgumentParser(prog="rco forest", add_help=False)
    f.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    _common(f)
    return f


def _forest(args: argparse.Namespace) -> Exit:
    from rco.core import forest
    sha = resolve_sha(repo_of(args), args.sha)
    if sha is None:
        return emit(forest.ForestReport(Forest("HEAD", ())), args.format, args.out)
    return emit(forest.ForestReport(forest.build_forest(repo_of(args), sha)), args.format, args.out)


def _pin_parser() -> argparse.ArgumentParser:
    pn = argparse.ArgumentParser(prog="rco pin", add_help=False)
    pn.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
    pn.add_argument("--for", dest="for_paths", nargs="+", required=True, metavar="FILE")
    _common(pn)
    return pn


def _pin(args: argparse.Namespace) -> Exit:
    from rco.ci import pin
    repo = repo_of(args)
    sha = gitread.resolve(repo, args.sha)
    return emit(pin.make_pin(repo, sha, args.for_paths), args.format, args.out)


def _drift_parser() -> argparse.ArgumentParser:
    dr = argparse.ArgumentParser(prog="rco drift", add_help=False)
    dr.add_argument("pins", nargs="+", type=Path, metavar="PIN", help="pin file or directory of *.json pins")
    dr.add_argument("--at", default="HEAD", help="commit to check (default: HEAD)")
    _common(dr)
    return dr


def _drift(args: argparse.Namespace) -> Exit:
    from rco.ci import pin
    repo = repo_of(args)
    files = pin.pin_files(args.pins)
    sha = gitread.resolve(repo, args.at)
    return emit(pin.drift(repo, files, sha), args.format, args.out)


# ------------------------------------------------------------------ metrics summary, bypass, check

def _summary_parser() -> argparse.ArgumentParser:
    sm = argparse.ArgumentParser(prog="rco metrics summary", add_help=False)
    sm.add_argument("paths", nargs="+", metavar="PATH",
                    help="rco-metrics.json file or a directory of them")
    sm.add_argument("--json", action="store_true", help="same as --format json")
    _common(sm)
    return sm


def _summary(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics
    fmt = "json" if args.json else args.format
    return emit(metrics.summarize(list(map(Path, args.paths))), fmt, args.out)


def _bypass_parser() -> argparse.ArgumentParser:
    bp = argparse.ArgumentParser(prog="rco metrics bypass", add_help=False)
    bp.add_argument("--base", default=None, help="check BASE..HEAD (default: the last --days days)")
    bp.add_argument("--days", type=int, default=None,
                    help="look back this many days when no --base (default: 14)")
    bp.add_argument("--window-min", type=int, default=240,
                    help="a pack run covers a commit made within this many minutes after it (default: 240)")
    bp.add_argument("--events", type=Path, default=None, help="events file (default: .rco/events.jsonl)")
    bp.add_argument("--strict", action="store_true", help="exit 1 when any code commit is uncovered")
    _common(bp)
    return bp


def _bypass(args: argparse.Namespace) -> Exit:
    from rco.core.config import worktree_top
    from rco.measure import bypass, events
    repo = repo_of(args)
    bypass.check_window(args.base, args.days, args.window_min)
    path = args.events or worktree_top(repo) / events.EVENTS_RELPATH
    found, bad = bypass.read_events(path)
    commits = bypass.code_commits(repo, args.base, args.days or 14)
    rep = bypass.bypass(repo, found, commits, args.window_min * 60, bad, args.strict)
    return emit(rep, args.format, args.out)


def _check_file_parser() -> argparse.ArgumentParser:
    ck = argparse.ArgumentParser(prog="rco metrics check", add_help=False)
    ck.add_argument("file", help="rco-metrics.json to check")
    return ck


def _check_file(args: argparse.Namespace) -> Exit:
    from rco.measure import metrics
    return metrics.check_file(Path(args.file))


DIFF = Spec("diff", "contract changes between two commits", _diff_parser, _diff)
AFFECTED = Spec("affected", "tests that can see the changes between two commits",
                _affected_parser, _affected)
INIT = Spec("init", "set up rco.toml, a CI report job and (with --hooks) a hook", _init_parser, _init)
LIVE = Spec("live", "check the map against captured real outputs", _live_parser, _live)
REPLAY = Spec("replay", "estimate rco's saving on this repo's last code commits",
              _replay_parser, _replay)
TRIAGE = Spec("triage", "hint per branch: clean or a structural brief (never rebases)",
              _triage_parser, _triage)
NOTICE = Spec("notice", "cross-PR contract notice: other branches using this PR's changes",
              _notice_parser, _notice)
PLAN = Spec("plan", "merge plan: what each branch changes that another uses", _plan_parser, _plan)
FOREST = Spec("forest", "print the computed Forest of a commit", _forest_parser, _forest)
PIN = Spec("pin", "pin the contract of files (commit it as the intended contract)", _pin_parser, _pin)
DRIFT = Spec("drift", "contract drift from committed pins (a report, not a block)",
             _drift_parser, _drift)
SUMMARY = Spec("metrics summary", "roll up many rco-metrics.json files", _summary_parser, _summary)
BYPASS = Spec("metrics bypass", "code commits with no rco pack run before them",
              _bypass_parser, _bypass)
CHECK_FILE = Spec("metrics check", "exit 1 unless the metrics file is present and complete",
                  _check_file_parser, _check_file)
