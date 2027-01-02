"""rco conform: code-to-model conformance from a declarative conformance.toml.

    rco conform [--base REV] [--protocol NAME] [--tier pr|release]
    rco conform check-ci [--manifest FILE]
    rco conform replay [--protocol NAME] [--trace FILE...] [--min-coverage PCT]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from rco.commands.common import Command, repo_of
from rco.conform.run import TIERS, run_cli
from rco.core.output import Exit


class ConformCommand(Command):
    name = "conform"
    help = "check code-to-model conformance from a declarative conformance.toml"
    default_format = "markdown"  # an agent reads the failures whole
    exit_note = ("a conformance failure, a tool error on an enforced protocol, a manifest weakening, "
                 "a trace replay or contract failure, or a CI path filter that misses a watched file")

    def add_arguments(self, p: argparse.ArgumentParser) -> None:
        p.add_argument("action", nargs="?", choices=("check-ci", "replay"), default=None,
                       metavar="check-ci|replay",
                       help="check-ci: verify CI path filters; replay: replay JSONL traces and report edge coverage")
        p.add_argument("--manifest", default="conformance.toml", metavar="FILE",
                       help="declarative manifest, relative to --repo (default: conformance.toml); "
                            "SPIN checks support ltl (-N), cc_defines (gcc -D), fairness (-f), "
                            "non_progress (-l/-DNP), assertions_only (-E), and memory_gib; "
                            "[ci] supports include_callers, selected=/run= selectors, and ci/test-select.toml")
        p.add_argument("--base", default=None, metavar="REV",
                       help="report manifest weakenings against this revision; in the pr tier, "
                            "run only protocols changed since it")
        p.add_argument("--protocol", default=None, metavar="NAME",
                       help="check or replay only this protocol")
        p.add_argument("--tier", choices=TIERS, default="pr",
                       help="pr: changed protocols only, cached results reused (default); "
                            "release: every protocol, cache ignored; both search exhaustively")
        p.add_argument("--log", type=Path, default=None, metavar="FILE",
                       help="write the full run log to FILE (stdout lists failures only)")
        p.add_argument("--trace", action="append", type=Path, default=[], metavar="FILE",
                       help="runtime JSONL trace file for replay (repeatable)")
        p.add_argument("--min-coverage", type=float, default=None, metavar="PCT",
                       help="fail replay if model-edge coverage percent is below PCT")
        p.add_argument("--baseline-coverage", type=Path, default=None, metavar="FILE",
                       help="previous coverage JSON report to compare for newly uncovered edges")
        p.add_argument("--gate-new-uncovered", action="store_true",
                       help="fail replay if any baseline-covered model edge is newly uncovered")
        p.add_argument("--classifier-mode", choices=("shadow", "off"), default=None,
                       help="optional shadow-only advisory plugin mode (default: shadow; never blocking)")

    def run(self, args: argparse.Namespace) -> Exit:
        if args.action == "check-ci":
            from rco.conform.check_ci import run_cli as check_ci_cli
            return check_ci_cli(repo_of(args), args.manifest, args.format, args.out, args.log)
        if args.action == "replay":
            from rco.conform.replay import run_cli as replay_cli
            return replay_cli(
                repo_of(args), args.manifest, args.protocol, args.trace,
                args.format, args.out,
                min_coverage=args.min_coverage,
                baseline_path=args.baseline_coverage,
                gate_new_uncovered=args.gate_new_uncovered,
            )
        return run_cli(repo_of(args), args.manifest, args.base, args.protocol,
                       args.format, args.out, args.log, args.tier,
                       classifier_mode=args.classifier_mode)


CONFORM = ConformCommand().spec()
