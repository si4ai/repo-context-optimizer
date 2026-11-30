"""The commands that build one report from one call: Command subclasses side by side.

Each command is a Command or ReportCommand (rco.commands.common) with its
own flags and a short run or report; the work is in rco.core, rco.ci,
rco.measure or rco.init. A command with logic of its own has its own file
(map, check, tree, update, metrics_measure).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Command, ReportCommand, repo_of, resolve_sha
from rco.core import gitread
from rco.core.forest_model import Forest
from rco.core.output import Exit, UsageError, emit


class Diff(ReportCommand):
    name = "diff"
    help = "contract changes between two commits"

    def add_arguments(self, d: argparse.ArgumentParser) -> None:
        d.add_argument("base", nargs="?", default=None,
                       help="base commit (default: merge-base of the default branch and HEAD)")
        d.add_argument("head", nargs="?", default=None, help="head commit (default: HEAD)")
        snap = d.add_mutually_exclusive_group()
        snap.add_argument("--staged", dest="snapshot", action="store_const", const="staged",
                          help="HEAD is the index; BASE defaults to HEAD")
        snap.add_argument("--worktree", dest="snapshot", action="store_const", const="worktree",
                          help="HEAD is the working tree (tracked and untracked, not ignored); "
                               "BASE defaults to HEAD")

    def report(self, args: argparse.Namespace):
        from rco.core import diff
        return diff.diff(repo_of(args), args.base, args.head, args.snapshot)


class Affected(ReportCommand):
    name = "affected"
    help = "tests that can see the changes between two commits"

    def add_arguments(self, a: argparse.ArgumentParser) -> None:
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
                       help="print only test paths, one per line (every test when run_all); "
                            "plain text whatever --format says")

    def report(self, args: argparse.Namespace):
        from rco.ci import affected
        from rco.core import config
        repo = repo_of(args)
        ignore = (*config.load(repo).affected_ignore, *args.ignore)
        res = affected.affected(repo, args.base, args.head, args.snapshot, ignore)
        return affected.AffectedReport(res, args.as_list)

    def run(self, args: argparse.Namespace) -> Exit:
        # card 1394: --list stays one path per line for `pytest $(rco affected --list)`
        return emit(self.report(args), "markdown" if args.as_list else args.format, args.out)


class InitCmd(Command):
    name = "init"
    help = "set up rco.toml, a CI report job and (with --hooks) a hook"

    def add_arguments(self, i: argparse.ArgumentParser) -> None:
        i.add_argument("--hooks", action="store_true", help="also install a post-merge hook")
        i.add_argument("--remove-hooks", action="store_true", help="remove rco's post-merge hook")
        i.add_argument("--no-config", dest="config", action="store_false", help="skip rco.toml")
        i.add_argument("--no-ci", dest="ci", action="store_false", help="skip the CI workflow")
        i.add_argument("--metrics", action="store_true",
                       help="also write and upload rco-metrics.json on pull requests")
        i.add_argument("--agents", action="store_true",
                       help="write the rco map pointer into agent instruction files")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco import init
        if args.hooks and args.remove_hooks:
            raise UsageError("init takes --hooks or --remove-hooks, not both")
        if args.metrics and not args.ci:
            raise UsageError("init --metrics needs the CI workflow (omit --no-ci)")
        rep = init.init(repo_of(args), args.config, args.ci, args.hooks, args.remove_hooks,
                        args.metrics, args.agents)
        return emit(rep, args.format, args.out)


class Live(ReportCommand):
    name = "live"
    help = "check the map against captured real outputs"

    def add_arguments(self, lv: argparse.ArgumentParser) -> None:
        lv.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        lv.add_argument("--schema", metavar="FILE", help="a SQL schema dump")
        lv.add_argument("--openapi", metavar="FILE", help="an OpenAPI or Swagger JSON document")
        lv.add_argument("--help-text", dest="help_texts", action="append", default=[],
                        metavar="CMD=FILE", help="a captured `CMD --help` (repeatable)")

    def report(self, args: argparse.Namespace):
        from rco.ci import live
        from rco.core import build
        repo = repo_of(args)
        sha = gitread.resolve(repo, args.sha)
        return live.live(build.build_map(repo, sha), args.schema, args.openapi, args.help_texts)


class ReplayCmd(ReportCommand):
    name = "replay"
    help = "estimate rco's saving on this repo's last code commits"

    def add_arguments(self, rp: argparse.ArgumentParser) -> None:
        rp.add_argument("--last", type=int, default=None,
                        help="code commits to replay (default: 10, or all with --since)")
        rp.add_argument("--since", default=None, metavar="DATE",
                        help="only commits since DATE (YYYY-MM-DD means midnight local time)")
        rp.add_argument("--max-files", type=int, default=50,
                        help="skip commits that change more code files than this (default: 50)")

    def report(self, args: argparse.Namespace):
        from rco.measure import metrics, replay
        name, count = metrics.counter()
        last = args.last if args.last is not None or args.since else 10
        return replay.replay(repo_of(args), last, args.max_files, count, name,
                             since=args.since)


class TriageCmd(ReportCommand):
    name = "triage"
    help = "hint per branch: clean or a structural brief (never rebases)"

    def add_arguments(self, r: argparse.ArgumentParser) -> None:
        r.add_argument("branches", nargs="+", metavar="BRANCH",
                       help="branch to hint about (at least one)")
        r.add_argument("--onto", default=None, help="target ref (default: the default branch)")

    def report(self, args: argparse.Namespace):
        from rco.ci import triage
        return triage.triage(repo_of(args), args.branches, args.onto)


class NoticeCmd(ReportCommand):
    name = "notice"
    help = "cross-PR contract notice: other branches using this PR's changes"

    def add_arguments(self, n: argparse.ArgumentParser) -> None:
        n.add_argument("others", nargs="+", metavar="BRANCH",
                       help="other branch to compare (at least one)")
        n.add_argument("--base", default=None, help="this PR's base (default: merge-base)")
        n.add_argument("--head", default=None, help="this PR's head (default: HEAD)")

    def report(self, args: argparse.Namespace):
        from rco.ci import triage
        return triage.notice(repo_of(args), args.base, args.head, args.others)


class Plan(ReportCommand):
    name = "plan"
    help = "merge plan: what each branch changes that another uses"

    def add_arguments(self, pl: argparse.ArgumentParser) -> None:
        pl.add_argument("first", metavar="BRANCH", help="a branch to compare")
        pl.add_argument("rest", nargs="+", metavar="BRANCH",
                        help="more branches (at least one more; two or more in total)")
        pl.add_argument("--base", default=None,
                        help="compare every pair against this commit "
                             "(default: each pair's own merge-base)")

    def report(self, args: argparse.Namespace):
        from rco.ci import plan
        return plan.plan(repo_of(args), [args.first, *args.rest], args.base)


class ForestCmd(Command):
    name = "forest"
    help = "print the computed Forest of a commit"

    def add_arguments(self, f: argparse.ArgumentParser) -> None:
        f.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import forest
        sha = resolve_sha(repo_of(args), args.sha)
        if sha is None:
            return emit(forest.ForestReport(Forest("HEAD", ())), args.format, args.out)
        return emit(forest.ForestReport(forest.build_forest(repo_of(args), sha)), args.format, args.out)


class Pin(ReportCommand):
    name = "pin"
    help = "pin the contract of files (commit it as the intended contract)"

    def add_arguments(self, pn: argparse.ArgumentParser) -> None:
        pn.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        pn.add_argument("--for", dest="for_paths", nargs="+", required=True, metavar="FILE")

    def report(self, args: argparse.Namespace):
        from rco.ci import pin
        repo = repo_of(args)
        sha = gitread.resolve(repo, args.sha)
        return pin.make_pin(repo, sha, args.for_paths)


class Drift(ReportCommand):
    name = "drift"
    help = "contract drift from committed pins (a report, not a block)"

    def add_arguments(self, dr: argparse.ArgumentParser) -> None:
        dr.add_argument("pins", nargs="+", type=Path, metavar="PIN", help="pin file or directory of *.json pins")
        dr.add_argument("--at", default="HEAD", help="commit to check (default: HEAD)")

    def report(self, args: argparse.Namespace):
        from rco.ci import pin
        repo = repo_of(args)
        files = pin.pin_files(args.pins)
        sha = gitread.resolve(repo, args.at)
        return pin.drift(repo, files, sha)


class Summary(Command):
    name = "metrics summary"
    help = "roll up many rco-metrics.json files"

    def add_arguments(self, sm: argparse.ArgumentParser) -> None:
        sm.add_argument("paths", nargs="+", metavar="PATH",
                        help="rco-metrics.json file or a directory of them")
        sm.add_argument("--json", action="store_true", help="same as --format json")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.measure import metrics
        fmt = "json" if args.json else args.format
        return emit(metrics.summarize(list(map(Path, args.paths))), fmt, args.out)


class BypassCmd(Command):
    name = "metrics bypass"
    help = "code commits with no rco map run before them"

    def add_arguments(self, bp: argparse.ArgumentParser) -> None:
        bp.add_argument("--base", default=None, help="check BASE..HEAD (default: the last --days days)")
        bp.add_argument("--days", type=int, default=None,
                        help="look back this many days when no --base (default: 14)")
        bp.add_argument("--window-min", type=int, default=240,
                        help="a map run covers a commit made within this many minutes after it (default: 240)")
        bp.add_argument("--events", type=Path, default=None, help="events file (default: .rco/events.jsonl)")
        bp.add_argument("--strict", action="store_true", help="exit 1 when any code commit is uncovered")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core.config import worktree_top
        from rco.measure import bypass, events
        repo = repo_of(args)
        bypass.check_window(args.base, args.days, args.window_min)
        path = args.events or worktree_top(repo) / events.EVENTS_RELPATH
        found, bad = bypass.read_events(path)
        commits = bypass.code_commits(repo, args.base, args.days or 14)
        rep = bypass.bypass(repo, found, commits, args.window_min * 60, bad, args.strict)
        return emit(rep, args.format, args.out)


class CheckFile(Command):
    name = "metrics check"
    help = "exit 1 unless the metrics file is present and complete"
    shared = False

    def add_arguments(self, ck: argparse.ArgumentParser) -> None:
        ck.add_argument("file", help="rco-metrics.json to check")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.measure import metrics
        return metrics.check_file(Path(args.file))


DIFF = Diff().spec()
AFFECTED = Affected().spec()
INIT = InitCmd().spec()
LIVE = Live().spec()
REPLAY = ReplayCmd().spec()
TRIAGE = TriageCmd().spec()
NOTICE = NoticeCmd().spec()
PLAN = Plan().spec()
FOREST = ForestCmd().spec()
PIN = Pin().spec()
DRIFT = Drift().spec()
SUMMARY = Summary().spec()
BYPASS = BypassCmd().spec()
CHECK_FILE = CheckFile().spec()
