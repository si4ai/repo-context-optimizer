"""The commands that build one report from one call: Command subclasses side by side.

Each command is a Command or ReportCommand (rco.commands.common) with its
own flags and a short run or report; the work is in rco.core, rco.ci,
rco.measure or rco.init. A command with logic of its own has its own file
(map, check, tree, update).
"""
from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path

from rco.commands.common import Command, ReportCommand, repo_of, resolve_sha, set_event
from rco.core import gitread
from rco.core.forest_model import Forest
from rco.core.output import Exit, UsageError, emit


class Diff(ReportCommand):
    name = "diff"
    help = "contract changes between two commits"
    default_format = "markdown"  # an agent reads the report whole
    exit_note = ("exit 1 means contract changes were found, not an error: the report is "
                 "complete (exit 0 means no contract change)")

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
        d.add_argument("--stale-docs", action="store_true",
                       help="list, per removed or changed contract, the doc spans that name it "
                            "and that this diff did not touch (README, docs/ Markdown, "
                            "docstrings; paths from the work-tree root)")
        d.add_argument("--doc-text", action="store_true",
                       help="with --stale-docs, print those spans once, verbatim, as Markdown "
                            "(implies --stale-docs and --format markdown)")
        d.add_argument("--max-tokens", type=int, default=None, metavar="N",
                       help="cap the report at N tokens; when it is larger, print compact path:line pointers instead (Markdown, or JSON with --format json). Default: [output] max_tokens in rco.toml, otherwise no cap. 0 disables the cap")

    def report(self, args: argparse.Namespace):
        from rco.core import diff, doclinks
        repo = repo_of(args)
        return doclinks.with_stale(diff.diff(repo, args.base, args.head, args.snapshot), repo,
                                   args.stale_docs, args.doc_text)

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import budget, doclinks
        budget.activate(args)
        fmt = doclinks.out_format(args.format, args.doc_text)
        return self.emit(self.report(args), fmt, args.out)


class Tests(ReportCommand):
    name = "tests"
    default_format = "markdown"  # an agent reads the selection whole; compact summary (card 1682)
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
                       help="changed paths no test reads (repeatable); a data or config file "
                            "with readers rco cannot see is declared in rco.toml as "
                            "[[tests.readers]] (paths, tests), else it runs every test")
        a.add_argument("--list", dest="as_list", action="store_true",
                       help="print only the selected tests, one per line (test file paths, or file::node IDs "
                            "where node selection applies; every test file when run_all); "
                            "plain text whatever --format says")
        a.add_argument("--passed", action="append", default=None, metavar="RECORD",
                       help="a tree already tested green, as `rco tests --record` printed it "
                            "(repeatable): select from the nearest one, or nothing when HEAD's "
                            "tree is one; only records from this environment count")
        a.add_argument("--record", action="store_true",
                       help="print HEAD's record for --passed (its tree, parents and environment "
                            "digest), and stop. A run of the direct set is not a full pass: the "
                            "record ends in -narrowed (it skips the same tree, never a base for "
                            "a later selection) unless --full or --cautious")
        a.add_argument("--full", action="store_true",
                       help="with --record: every test passed on this tree")
        a.add_argument("--cautious", action="store_true",
                       help="widen the selection wherever rco is unsure (also [tests] cautious = "
                            "true in rco.toml); without it, only the tests that directly reach "
                            "the change (docs/guide/test-selection.md)")
        a.add_argument("--os", dest="os_name", choices=("linux", "windows", "macos"), default=None,
                       help="keep only the tests that matter on this OS: linux keeps every test not "
                            "marked for Windows or macOS only; windows and macos keep the tests that "
                            "touch an OS boundary themselves (not a plain program spawn) or are marked "
                            "for that OS, plus the [tests] os_smoke set in rco.toml, and widen to the "
                            "spawn tests a change selects only when the change touches an OS-boundary "
                            "file. Alone, it reads every test at HEAD; with BASE, HEAD, --staged, "
                            "--worktree or --passed it intersects the change's selection "
                            "(docs/guide/os-test-selection.md)")
        a.add_argument("--explain", action="store_true",
                       help="with --os and --format markdown: the reason each test was kept "
                            "(marker, file name, annotation, direct OS API, or the test-side import "
                            "chain to one); JSON always has why")
        a.add_argument("--page", type=int, default=None, metavar="N",
                       help="Markdown summary: page of selected tests to show, 1-indexed (default: 1)")
        a.add_argument("--limit", type=int, default=None, metavar="N",
                       help="Markdown summary: selected tests per page (default: 20); 0 shows every one")
        a.add_argument("--all", dest="show_all", action="store_true",
                       help="Markdown summary: show every selected test (same as --limit 0)")
        a.add_argument("--filter", dest="text", default=None, metavar="TEXT",
                       help="Markdown summary: keep selected tests whose path or node ID contains TEXT "
                            "(case-insensitive); the totals still count the whole selection")

    def report(self, args: argparse.Namespace):
        from rco.ci import affected
        from rco.core import config
        repo = repo_of(args)
        from rco.ci import os_select
        os_report = os_select.from_args(args, repo)  # --os: None when --os is not given
        if os_report is not None:
            return os_report
        if args.record:
            from rco.ci import passed
            return passed.record_report(repo, args.head or args.base or "HEAD", args.snapshot,
                                        args.passed, args.full or args.cautious)
        if args.passed is not None and args.snapshot:
            raise UsageError("--passed compares commits, not --staged or --worktree")
        cfg = config.load(repo)
        ignore = (*cfg.tests_ignore, *args.ignore)
        res = affected.affected(repo, args.base, args.head, args.snapshot, ignore, args.passed,
                                cautious=args.cautious or cfg.tests_cautious,
                                fingerprints=cfg.tests_fingerprints, readers=cfg.tests_readers)
        return affected.AffectedReport(res, args.as_list)

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.ci.affected import compact
        # card 1394: --list stays one path per line for `pytest $(rco tests --list)`
        # card 1682: Markdown is a compact paged summary; JSON and --record stay complete
        return compact.emit_tests(self.report(args), args)


class InitCmd(Command):
    name = "init"
    help = "set up rco.toml, a CI report job and (with --hooks) a hook"
    default_format = "markdown"  # an agent reads the report whole

    def add_arguments(self, i: argparse.ArgumentParser) -> None:
        i.add_argument("--hooks", action="store_true", help="also install a post-merge hook")
        i.add_argument("--remove-hooks", action="store_true", help="remove rco's post-merge hook")
        i.add_argument("--no-config", dest="config", action="store_false", help="skip rco.toml")
        i.add_argument("--no-ci", dest="ci", action="store_false", help="skip the CI workflow")
        i.add_argument("--metrics", action="store_true",
                       help="also write and upload rco-metrics.json on pull requests")
        i.add_argument("--agents", action="store_true",
                       help="write the rco map pointer into agent instruction files and the MCP client config for rco mcp")
        i.add_argument("--ci-tests", action="store_true",
                       help="also write .github/workflows/rco-tests.yml: run only the tests "
                            "rco tests selects, never rerun tests on a tree that already passed")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco import init
        if args.hooks and args.remove_hooks:
            raise UsageError("init takes --hooks or --remove-hooks, not both")
        if args.metrics and not args.ci:
            raise UsageError("init --metrics needs the CI workflow (omit --no-ci)")
        rep = init.init(repo_of(args), args.config, args.ci, args.hooks, args.remove_hooks,
                        args.metrics, args.agents, args.ci_tests)
        return emit(rep, args.format, args.out)


class Verify(ReportCommand):
    name = "verify"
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


class BaselineCmd(ReportCommand):
    name = "baseline"
    help = "per-commit token estimate of outlined changed parts, or --grep for grep+ctags"

    def add_arguments(self, rp: argparse.ArgumentParser) -> None:
        rp.add_argument("--last", type=int, default=None,
                        help="code commits to estimate (default: 10, or all with --since or --pr)")
        rp.add_argument("--since", default=None, metavar="DATE",
                        help="only commits since DATE (YYYY-MM-DD means midnight local time)")
        rp.add_argument("--max-files", type=int, default=50,
                        help="skip commits that change more code files than this (default: 50)")
        rp.add_argument("--grep", action="store_true",
                        help="grep+ctags estimate on the same files, same JSON shape")
        rp.add_argument("--pr", type=int, default=None, metavar="N",
                        help="commits of pull request N (its base..head), same JSON")
        rp.add_argument("--tasks", action="store_true",
                        help="tokens to finish five fixed tasks, rco against grep or git, each "
                             "with a truth answer (rco.baseline.tasks/1); a modeled agent, not "
                             "a live run; takes only --max-files")

    def report(self, args: argparse.Namespace):
        from rco.measure import baseline, metrics
        name, count = metrics.counter()
        if args.tasks:
            from rco.measure import tasks
            return tasks.from_args(repo_of(args), args, count, name)
        last = args.last
        if last is None and not args.since and args.pr is None:
            last = 10
        method = baseline.METHOD_GREP if args.grep else baseline.METHOD_RCO
        return baseline.baseline(repo_of(args), last, args.max_files, count, name,
                                 since=args.since, method=method, pr=args.pr)


class MergeCheckCmd(ReportCommand):
    name = "merge-check"
    help = ("text conflicts and affected branches per branch; --order for a merge order; "
            "--planned for a claim-time overlap hint")
    default_format = "markdown"  # an agent reads the report whole
    exit_note = ("exit 1 means text conflicts (or, with --order, pair findings) were found, "
                 "not an error: the report is complete")

    def add_arguments(self, r: argparse.ArgumentParser) -> None:
        r.add_argument("branches", nargs="+", metavar="BRANCH",
                       help="branch to check (at least one; two or more with --order)")
        r.add_argument("--order", action="store_true",
                       help="report a safe merge order for the branches (needs two or more)")
        r.add_argument("--detail", action="store_true",
                       help="with --order, list every file, use and test of each pair "
                            "(default: the first 10 of each, with the count)")
        r.add_argument("--onto", default=None,
                       help="target ref (default: the default branch: origin/HEAD, main or "
                            "master; pass --onto HEAD on a detached checkout)")
        r.add_argument("--base", default=None,
                       help="this PR's base, or with --order every branch's base "
                            "(default: merge-base; with --order, each branch's merge-base "
                            "with --onto)")
        r.add_argument("--head", default=None, help="this PR's head (default: HEAD)")
        r.add_argument("--planned", default=None, metavar="FILE",
                       help="a card's planned file list (FILE, or - for stdin): hint which "
                            "other cards' lists and which BRANCHes overlap it; never blocks")
        r.add_argument("--card", default=None, help="with --planned, this card's name")
        r.add_argument("--others", default=None, metavar="FILE",
                       help="with --planned, other cards' planned lists (rco.plans/1 JSON)")

    def report(self, args: argparse.Namespace):
        from rco.ci import overlap, plan, triage
        repo = repo_of(args)
        if args.planned is not None or args.card or args.others:
            rep = overlap.planned(repo, args.branches, args.planned, args.card, args.others,
                                  args.onto, args.order, args.base, args.head)
            set_event(rep.event_fields())
            return rep
        if args.order:
            if len(args.branches) < 2:
                raise UsageError("merge-check --order needs two or more BRANCH")
            return dataclasses.replace(
                plan.plan(repo, args.branches, args.base, progress="rco merge-check",
                          onto=args.onto), detail=args.detail)
        return triage.merge_check(repo, args.branches, args.onto, args.base, args.head,
                                  progress="rco merge-check")


class ForestCmd(Command):
    name = "forest"
    help = "print the computed Forest of a commit"
    default_format = "markdown"  # an agent reads the report whole

    def add_arguments(self, f: argparse.ArgumentParser) -> None:
        f.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import forest
        sha = resolve_sha(repo_of(args), args.sha)
        if sha is None:
            return emit(forest.ForestReport(Forest("HEAD", ())), args.format, args.out)
        return emit(forest.ForestReport(forest.build_forest(repo_of(args), sha)), args.format, args.out)


class SuspectsCmd(ReportCommand):
    name = "suspects"
    help = "lines worth a second look: hidden code, backdoors, weakened checks (candidates, not a verdict)"
    default_format = "markdown"  # an agent reads the report whole

    def add_arguments(self, s: argparse.ArgumentParser) -> None:
        s.add_argument("revs", nargs="*", metavar="REV",
                       help="the commit to read (default: HEAD); with --diff, BASE and HEAD")
        s.add_argument("--diff", action="store_true",
                       help="read only what a change adds, plus the checks only a change shows "
                            "(a check removed, a file that gained a power)")
        snap = s.add_mutually_exclusive_group()
        snap.add_argument("--staged", dest="snapshot", action="store_const", const="staged",
                          help="HEAD is the index")
        snap.add_argument("--worktree", dest="snapshot", action="store_const", const="worktree",
                          help="HEAD is the working tree (tracked and untracked, not ignored)")
        s.add_argument("--min-confidence", choices=("low", "medium", "high"), default="medium",
                       help="list findings at this confidence or higher (default: medium)")
        s.add_argument("--ignore", action="append", default=[], metavar="GLOB",
                       help="paths not to read (repeatable)")
        s.add_argument("--scope", action="append", default=[], metavar="GLOB",
                       help="with --diff, the paths the change says it touches; others are flagged")
        s.add_argument("--strict", action="store_true", help="exit 1 when anything is listed")
        s.add_argument("--slice-mode", choices=("files", "symbols"), default=None,
                       help="also print the flagged files as an LLM-ready slice: whole files (files) "
                            "or only the symbols and lines around each finding (symbols)")
        s.add_argument("--classifier-mode", choices=("off", "shadow"), default=None,
                       help="shadow runs the bundled rco_suspects v0004 classifier beside the "
                            "rule-based scan and appends one JSON line per run to the shadow log; "
                            "the rule-based report stays the only decision and is unchanged "
                            "(default: shadow, or RCO_SUSPECTS_CLASSIFIER_MODE; pass off to opt out). "
                            "the classifier uses its recall profile: gray items count as malicious, "
                            "preferring a false positive over a missed sample")
        s.add_argument("--shadow-log", default=None, metavar="FILE",
                       help="with --classifier-mode shadow, the JSONL file to append to "
                            "(default: .rco/shadow/rco_suspects.jsonl under the repo when .rco/ exists, otherwise $XDG_CACHE_HOME/rco/shadow/rco_suspects.jsonl, or ~/.cache/rco/shadow/rco_suspects.jsonl when XDG_CACHE_HOME is unset)")

    def report(self, args: argparse.Namespace):
        from rco.ci import suspects
        return suspects.suspects(repo_of(args), args.revs, args.diff, args.snapshot, args.ignore,
                                 args.scope, args.min_confidence, args.strict, args.slice_mode,
                                 args.classifier_mode, args.shadow_log)


class FingerprintCmd(ReportCommand):
    name = "fingerprint"
    help = "one hash per key of a function's output over a fixed corpus (for [[tests.fingerprint]])"

    def add_arguments(self, f: argparse.ArgumentParser) -> None:
        f.add_argument("--call", required=True, metavar="MODULE:FUNCTION",
                       help="the function to measure, called as func(text, arg) for every corpus "
                            "text and key")
        f.add_argument("--path", action="append", default=[], metavar="DIR",
                       help="a directory of the current tree put first on the import path "
                            "(repeatable)")
        f.add_argument("--key", dest="keys", action="append", default=[], metavar="NAME[=ARG]",
                       help="a key to hash under; ARG is what func gets (default NAME) (repeatable)")
        f.add_argument("--keys-from", action="append", default=[], metavar="MODULE:ATTR",
                       help="also every key of this mapping or iterable, when the code has it")
        f.add_argument("--fields", default="", metavar="A,B",
                       help="hash these attributes of each result, not its repr")
        f.add_argument("--dir", default="", metavar="DIR",
                       help="corpus: every readable text file under DIR (200000 bytes at most)")
        f.add_argument("--source-strings", "--py-strings", dest="source_strings", action="store_true",
                       help="corpus: also the string literals of source files under --dir "
                            "(--py-strings is a deprecated alias)")
        f.add_argument("--generate", type=int, default=0, metavar="N",
                       help="corpus: N random texts joined from the pieces")
        f.add_argument("--seed", type=int, default=0, help="seed of the random texts (default 0)")
        f.add_argument("--pieces-json", default='["a"]', metavar="JSON",
                       help="the pieces to join, a JSON list of strings")
        f.add_argument("--max-pieces", type=int, default=40, metavar="N",
                       help="most pieces in one random text (default 40)")

    def report(self, args: argparse.Namespace):
        from rco.ci import fingerprint
        return fingerprint.compute(args, repo_of(args))


class TouchCmd(ReportCommand):
    name = "touch"
    help = ("callers (a calling unit in Python, a reference line in other languages), files and "
            "selected tests for a planned list of symbols (no diff yet)")
    default_format = "markdown"
    exit_note = ("exit 1 means at least one symbol was unmatched or ambiguous: the report is "
                 "complete (exit 0 means every symbol matched uniquely)")

    def add_arguments(self, t: argparse.ArgumentParser) -> None:
        t.add_argument("symbols", nargs="*", metavar="SYMBOL",
                       help="planned function, method (Type.method), type/class or qualified "
                            "(path:name or module:name) symbol names")
        t.add_argument("--from-file", type=Path, default=None, metavar="FILE",
                       help="read planned symbol names from FILE, one per line (# comments ignored)")
        t.add_argument("--sha", default=None,
                       help="commit to inspect (default: HEAD)")
        t.add_argument("--ignore", action="append", default=[], metavar="GLOB",
                       help="paths no test reads (repeatable)")
        t.add_argument("--list", dest="as_list", action="store_true",
                       help="print only the selected test nodes, one per line (plain text)")
        t.add_argument("--cautious", action="store_true",
                       help="widen the selection wherever rco is unsure (same as rco tests --cautious)")

    def report(self, args: argparse.Namespace):
        from rco.ci import touch
        from rco.core import config
        repo = repo_of(args)
        syms = touch.load_symbols(args.symbols, args.from_file)
        cfg = config.load(repo)
        ignore = (*cfg.tests_ignore, *args.ignore)
        res = touch.touch(repo, syms, args.sha, ignore, cautious=args.cautious or cfg.tests_cautious)
        return touch.TouchReport(res, args.as_list)

    def run(self, args: argparse.Namespace) -> Exit:
        return self.emit(self.report(args), "markdown" if args.as_list else args.format, args.out)


class McpCmd(Command):
    name = "mcp"
    help = "serve rco to agents over MCP on stdin/stdout (map --for, touch, tests, suspects)"

    def add_arguments(self, m: argparse.ArgumentParser) -> None:
        m.add_argument("--stdio", action="store_true",
                       help="serve on stdin/stdout (the default and only transport)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco import mcp
        return Exit(mcp.serve())



DIFF = Diff().spec()
TESTS = Tests().spec()
INIT = InitCmd().spec()
VERIFY = Verify().spec()
BASELINE = BaselineCmd().spec()
MERGE_CHECK = MergeCheckCmd().spec()
FOREST = ForestCmd().spec()
SUSPECTS = SuspectsCmd().spec()
FINGERPRINT = FingerprintCmd().spec()
TOUCH = TouchCmd().spec()
MCP = McpCmd().spec()
