"""rco map: the module map for an agent, JSON by default (card 1388).

--imports answers with the normalized external imports of each code file instead (card 1623).

The store is read and lazily filled, never created; untracked --for paths are matched against
the same snapshot pack() uses.

--list, --search and --get look nodes up in that same map (card 1391).
A plain read fills the store lazily: when a store exists and lacks the
commit's Trees, they are built from git and saved, then the sha index; it
never moves a pointer and never creates a store. --preload publishes a
commit (it replaces the old update command) and --clear empties the store (card 1403)."""
from __future__ import annotations

import argparse

from rco.commands.common import Command, repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.output import Exit, emit
from rco.core.record import note_map



class MapCommand(Command):
    name = "map"
    help = ("module map for an agent; with --for, Markdown by default: the owning "
            "modules and the imported modules, and the signatures of the imported "
            "symbols the files name (--format json for JSON)")

    def add_arguments(self, k: argparse.ArgumentParser) -> None:
        k.add_argument("sha", nargs="?", default="HEAD", help="commit (default: HEAD)")
        k.add_argument("--preload", action="store_true",
                       help="publish the commit to the store and move the pointer "
                            "(creates the store); prints a Markdown summary of counts "
                            "by default, and --format json prints the full rco.update/1 "
                            "report with the extracted and queued module lists")
        k.add_argument("--clear", action="store_true",
                       help="empty the store for this repo: Trees, index, prose and the "
                            "pointer (all pointers without --name); with --preload, clear first")
        k.add_argument("--name", default=None,
                       help="pointer name for --preload or --clear (default: main)")
        k.add_argument("--for", dest="for_paths", nargs="+", default=None, metavar="FILE",
                       help="paths whose imported files get outlined; Markdown by default, "
                       "--format json for JSON")
        k.add_argument("--list", dest="list_key", nargs="?", const="", default=None,
                       metavar="KIND|PATH",
                       help="list the map's nodes as a JSON list; a kind or a path filters it")
        k.add_argument("--search", default=None, metavar="REGEX",
                       help="list the nodes whose name or module matches REGEX, filtered by the "
                            "resolved [filters] threshold (recall default 0.30 keeps every hit; "
                            "precision 0.70 keeps closer name matches)")
        k.add_argument("--get", default=None, metavar="NAME",
                       help="list the nodes with this name or module (always a list: names collide)")
        k.add_argument("--docs", action="store_true",
                       help="add docs: [{path, start, end}] to each node a README or docs/ "
                            "Markdown file or a docstring names as code (paths from the "
                            "work-tree root; pointers only, no text)")
        k.add_argument("--doc-text", action="store_true",
                       help="with the docs pointers, print every linked doc span once, "
                            "verbatim, as Markdown (implies --docs and --format markdown)")
        k.add_argument("--doc-refs", action="store_true",
                       help="instead of the map: doc mentions of flags and subcommands that "
                            "do not exist, commands and flags no doc names, and the share of "
                            "public contracts and doc sections with an exact doc link")
        k.add_argument("--doc-sync", action="store_true",
                       help="instead of the map: bidirectional docs <-> code consistency across "
                            "trees and forest (dead CLI/flag/symbol/path refs and undocumented "
                            "contracts with suggested docs); Markdown by default, --format json for JSON")
        k.add_argument("--imports", dest="import_names", action="store_true",
                       help="instead of the map: the normalized external imports (packages, crates, "
                            "namespaces) of each code file, or of the --for files; Markdown with --for, "
                            "JSON otherwise")
        k.add_argument("--ignore", action="append", default=[], metavar="GLOB",
                       help="glob to skip doc or code paths in --doc-sync (repeatable; "
                            "added to [docs] ignore in rco.toml)")
        k.add_argument("--diff", nargs="?", const="", default=None, metavar="BASE",
                       help="with --doc-sync: scope findings to drift introduced or touched since "
                            "BASE (default: merge-base with the default branch, or HEAD~1)")
        from rco.core.filters import FILTER_HELP_TEXT, PRESET_NAMES
        k.add_argument("--strict", action="store_true",
                       help="with --doc-sync: exit 1 when actionable drift findings are reported")
        k.add_argument("--filter-preset", choices=PRESET_NAMES, default=None,
                       help=FILTER_HELP_TEXT)
        k.add_argument("--threshold", type=float, default=None, metavar="FLOAT",
                       help="override global filter threshold in [0.0, 1.0] (beats --filter-preset and rco.toml)")
        k.add_argument("--class-threshold", action="append", default=[], metavar="CLASS=FLOAT",
                       help="per-class filter threshold override in [0.0, 1.0] (repeatable; highest precedence)")
        k.add_argument("--classifier-mode", choices=("off", "shadow"), default=None,
                       help="with --for, shadow scores the --for query and the candidate files with "
                            "the bundled rco_concepts v0002 model (cycle 10 CPU blend, standard library "
                            "only; RCO_CONCEPTS_SHADOW_MODEL overrides the model directory) and "
                            "appends one JSON line per query and per file to the shadow log; the map, "
                            "stdout and exit code stay unchanged (default: shadow, or "
                            "RCO_CONCEPTS_CLASSIFIER_MODE; pass off to opt out). recall profile: gray labels count as "
                            "accepted, preferring an extra candidate over a missed concept")
        k.add_argument("--max-tokens", type=int, default=None, metavar="N",
                       help="cap the report at N tokens; when it is larger, print compact path:line pointers instead (Markdown, or JSON with --format json). Default: [output] max_tokens in rco.toml, otherwise no cap. 0 disables the cap")
        k.add_argument("--shadow-log", default=None, metavar="FILE",
                       help="with shadow mode, the JSONL file to append to "
                            "(default: .rco/shadow/rco_concepts.jsonl under the repo when .rco/ exists, otherwise $XDG_CACHE_HOME/rco/shadow/rco_concepts.jsonl, or ~/.cache/rco/shadow/rco_concepts.jsonl when XDG_CACHE_HOME is unset)")

    def run(self, args: argparse.Namespace) -> Exit:
        from rco.core import budget, doclinks, externals, filters, maplookup, pack, update
        budget.activate(args)
        q = maplookup.query(args.list_key, args.search, args.get)
        repo = repo_of(args)
        filters.check_cli_filters(repo, preset=args.filter_preset, threshold=args.threshold, class_thresholds=args.class_threshold)
        if args.import_names:
            return emit(externals.report(repo, resolve_sha(repo, args.sha), args.for_paths), doclinks.map_format(args, q), args.out)
        if args.preload or args.clear or args.name is not None:
            return emit(update.map_store(repo, args.sha, args.preload, args.clear, args.name,
                                         lookup=q is not None or bool(args.for_paths)),
                        update.store_format(args.format, args.format_given, args.preload), args.out)
        from rco.models.rco_concepts.shadow import map_pack_with_shadow
        sha, p = map_pack_with_shadow(repo, args, update.store_for_map, warn_unmatched_for)
        set_event(pack.event_fields(p))
        note_map(p, repo, args.for_paths)
        report = pack.PackReport(p, " ".join(args.for_paths or ()))
        return emit(doclinks.answer(report, q, repo, sha, args), doclinks.map_format(args, q), args.out)


MAP = MapCommand().spec()
