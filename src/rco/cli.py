"""rco command line (tree-contract section 8)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from rco import __version__
from rco.ci import check
from rco.core import build, canon, diff, gitread
from rco.core.forest_model import DEFAULT_BUDGET, Forest
from rco.core.model import Map
from rco.core.output import Exit, UsageError, emit, note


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



def _resolve_sha(repo: Path, rev: str) -> str | None:
    """Commit SHA, or None when rev is HEAD and the repo has no commits yet."""
    if rev == "HEAD" and not gitread.has_commit(repo, "HEAD"):
        return None
    return gitread.resolve(repo, rev)


def _warn_unmatched_for(repo: Path, sha: str | None, for_paths: list[str] | None) -> None:
    """a typo in --for must not look like success; print a warning on stderr."""
    if not for_paths:
        return
    if sha is None:
        note("no module owns the --for paths: " + ", ".join(for_paths))
        return
    from rco.core import modules
    layout = modules.layout_at(repo, sha)
    known = {layout.module_of(e.path) for e in gitread.ls_tree(repo, sha)
             if e.mode != gitread.MODE_SUBMODULE}
    missed = [p for p in for_paths if layout.module_of(modules.for_path(p)) not in known]
    if missed:
        note("no module owns the --for paths: " + ", ".join(missed))


@dataclass(frozen=True)
class MapReport:
    map: Map

    def to_obj(self) -> dict:
        return canon.map_to_obj(self.map)

    def to_markdown(self) -> str:
        from rco.core.render import map_markdown
        return map_markdown(self.map)

    def exit_code(self) -> Exit:
        return Exit.OK


def _read_claim(path: str) -> Map | Forest:
    """A claimed rco.map/1 or rco.forest/1 file."""
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise UsageError(f"unreadable map {path}: {e}") from None
    schema = obj.get("schema") if isinstance(obj, dict) else None
    try:
        if schema == "rco.map/1":
            return canon.map_from_obj(obj)
        if schema == "rco.forest/1":
            from rco.core.forest_model import forest_from_obj
            return forest_from_obj(obj)
    except (ValueError, KeyError, TypeError) as e:
        kind = "map" if schema == "rco.map/1" else "forest"
        raise UsageError(f"unreadable {kind} {path}: {e}") from None
    raise UsageError(f"unreadable map {path}: schema must be rco.map/1 or rco.forest/1")


def run(args: argparse.Namespace) -> Exit:
    if args.cmd == "metrics" and getattr(args, "metrics_cmd", None) == "check":
        from rco.measure import metrics
        return metrics.check_file(Path(args.file))
    repo = Path(args.repo)
    if args.cmd == "tree":
        sha = _resolve_sha(repo, args.sha)
        _warn_unmatched_for(repo, sha, args.for_paths)
        if sha is None:
            return emit(MapReport(Map("HEAD", ())), args.format, args.out)
        return emit(MapReport(build.build_map(repo, sha, args.for_paths)), args.format, args.out)
    if args.cmd == "check":
        if args.selftest:
            return emit(check.selftest(), args.format, args.out)
        if args.map is None:
            raise UsageError("check needs MAP or FOREST or --selftest")
        claim = _read_claim(args.map)
        if isinstance(claim, Forest):
            sha = gitread.resolve(repo, args.sha or claim.sha)
            return emit(check.check(repo, sha, claimed_forest=claim), args.format, args.out)
        m = claim
        sha = gitread.resolve(repo, args.sha or m.sha)
        from rco.core.config import open_store
        store = open_store(repo, create=False)  # read only: check never creates a store
        return emit(check.check(repo, sha, m, store), args.format, args.out)
    if args.cmd == "diff":
        return emit(diff.diff(repo, args.base, args.head, args.snapshot), args.format, args.out)
    if args.cmd == "affected":
        from rco.ci import affected
        from rco.core import config
        ignore = (*config.load(repo).affected_ignore, *args.ignore)
        res = affected.affected(repo, args.base, args.head, args.snapshot, ignore)
        return emit(affected.AffectedReport(res, args.as_list), args.format, args.out)
    if args.cmd == "init":
        from rco import init
        if args.hooks and args.remove_hooks:
            raise UsageError("init takes --hooks or --remove-hooks, not both")
        if args.metrics and not args.ci:
            raise UsageError("init --metrics needs the CI workflow (omit --no-ci)")
        rep = init.init(repo, args.config, args.ci, args.hooks, args.remove_hooks,
                        args.metrics, args.agents)
        return emit(rep, args.format, args.out)
    if args.cmd == "metrics":
        from rco.measure import metrics
        if args.metrics_cmd == "summary":
            if args.json:
                args.format = "json"
            return emit(metrics.summarize([Path(p) for p in args.paths]),
                        args.format, args.out)
        if args.metrics_cmd == "measure":
            pack_text = ""
            if args.pack:
                try:
                    pack_text = Path(args.pack).read_text(encoding="utf-8")
                except OSError as e:
                    raise UsageError(f"unreadable pack {args.pack}: {e}") from None
            name, count = metrics.counter()
            doc = metrics.write_metrics(repo, args.base, args.head, args.pr,
                                        pack_text, args.budget, count, name)
            if doc.get("pack_overrun"):
                note(f"pack used ~{doc.get('pack_used')} estimated tokens, "
                     f"over the budget of {doc.get('pack_budget')}")
            metrics.announce_pack_budget(doc.get("pack_used"), int(doc["pack_budget"]))
            return emit(metrics.MetricsReport(doc), args.format, args.out)
        if args.metrics_cmd == "bypass":
            from rco.measure import bypass, events
            from rco.core.config import worktree_top
            if args.days is not None and args.base:
                raise UsageError("bypass takes --base or --days, not both")
            if args.days is not None and args.days < 1:
                raise UsageError("--days must be at least 1")
            if args.window_min < 0:
                raise UsageError("--window-min must not be negative")
            path = args.events or worktree_top(repo) / events.EVENTS_RELPATH
            found, bad = bypass.read_events(path)
            commits = bypass.code_commits(repo, args.base, args.days or 14)
            rep = bypass.bypass(repo, found, commits, args.window_min * 60, bad, args.strict)
            return emit(rep, args.format, args.out)
        raise UsageError(f"unknown command metrics {args.metrics_cmd}")
    if args.cmd == "live":
        from rco.ci import live
        sha = gitread.resolve(repo, args.sha)
        rep = live.live(build.build_map(repo, sha), args.schema, args.openapi, args.help_texts)
        return emit(rep, args.format, args.out)
    if args.cmd == "update":
        from rco.core import update
        from rco.prose import drain_queue
        from rco.core.config import open_store
        store = open_store(repo, create=True)
        res = update.update(repo, store, args.new, args.name)
        drain_queue(repo, store, args.name)  # mined prose: queue is not a separate CLI step
        return emit(update.UpdateReport(res), args.format, args.out)
    if args.cmd == "triage":
        from rco.ci import triage
        return emit(triage.triage(repo, args.branches, args.onto), args.format, args.out)
    if args.cmd == "plan":
        from rco.ci import plan
        return emit(plan.plan(repo, [args.first, *args.rest], args.base), args.format, args.out)
    if args.cmd == "notice":
        from rco.ci import triage
        return emit(triage.notice(repo, args.base, args.head, args.others), args.format, args.out)
    if args.cmd == "forest":
        from rco.core import forest
        sha = _resolve_sha(repo, args.sha)
        if sha is None:
            return emit(forest.ForestReport(Forest("HEAD", ())), args.format, args.out)
        return emit(forest.ForestReport(forest.build_forest(repo, sha)), args.format, args.out)
    if args.cmd == "pack":
        from rco.core import pack
        sha = _resolve_sha(repo, args.sha)
        _warn_unmatched_for(repo, sha, args.for_paths)
        if sha is None:
            p = pack.empty_pack(args.budget)
            if p.used > p.budget:
                note(f"pack used ~{p.used} tokens, over the budget of {p.budget}")
            _set_pack_event(p)
            return emit(pack.PackReport(p, " ".join(args.for_paths or ())), args.format, args.out)
        from rco.core.config import open_store
        store = open_store(repo, create=False)  # read only: pack never creates a store
        p = pack.pack(repo, sha, args.for_paths, args.budget, store)
        if p.used > p.budget:
            note(f"pack used ~{p.used} tokens, over the budget of {p.budget}")
        _set_pack_event(p)
        return emit(pack.PackReport(p, " ".join(args.for_paths or ())), args.format, args.out)
    if args.cmd == "replay":
        from rco.measure import metrics, replay
        name, count = metrics.counter()
        last = args.last if args.last is not None or args.since else 10
        return emit(replay.replay(repo, last, args.budget, args.max_files, count, name,
                                  since=args.since),
                    args.format, args.out)
    if args.cmd == "pin":
        from rco.ci import pin
        sha = gitread.resolve(repo, args.sha)
        return emit(pin.make_pin(repo, sha, args.for_paths), args.format, args.out)
    if args.cmd == "drift":
        from rco.ci import pin
        files = pin.pin_files(args.pins)
        sha = gitread.resolve(repo, args.at)
        return emit(pin.drift(repo, files, sha), args.format, args.out)
    raise UsageError(f"unknown command {args.cmd}")


_pack_event: dict | None = None


def _set_pack_event(p: object) -> None:
    """Stash pack token fields for the events line (card 1351)."""
    global _pack_event
    from rco.core.pack import NOOP_NOTES
    notes = getattr(p, "notes", ())
    used = int(getattr(p, "used"))
    budget = int(getattr(p, "budget"))
    _pack_event = {
        "pack_tokens": used,
        "pack_budget": budget,
        "pack_skipped": any(n in notes for n in NOOP_NOTES),
        "pack_overrun": max(0, used - budget),
    }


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
        global _pack_event
        pack = _pack_event
        _pack_event = None
        events.record(repo, cmd, code, t0, start_wall, for_paths, pack)
    return code
