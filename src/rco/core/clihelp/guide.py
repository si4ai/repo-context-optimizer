"""workflow guidance that every `rco --help` and `rco <command> --help` prints.

Each command has a Guide: when to use it, copy-pasteable examples, its defaults and the
Markdown versus JSON output rule. The epilog is rendered with a raw formatter, so each
example stays on its own line and can be copied as is. This replaces a separate skill:
an agent reads `rco --help` once and knows which command answers which repo question.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    """the help epilog of one command (or of `rco` itself)."""

    when: tuple[str, ...]
    examples: tuple[str, ...]
    defaults: tuple[str, ...]
    output: tuple[str, ...]
    example: str  # the one working command an error message suggests


FORMAT_RULE = (
    "Markdown for whole-context reading, JSON for slicing: `rco tree`, `rco forest`, `rco diff`, "
    "`rco merge-check`, `rco suspects`, `rco init`, `rco touch`, `rco map --for FILE...` and "
    "`rco map --doc-sync` and `rco tests` (a compact paged summary) print compact Markdown by default; outputs meant for slicing or scripts "
    "(`rco verify`, `rco baseline`, `rco fingerprint`, the whole-repo `rco map` and "
    "`rco map --list/--search/--get/--clear/--doc-refs`) print JSON by default. "
    "--format markdown (or md) and --format json, or the shorthands --md and --json, override either."
)

# DEFAULT_BASE in examples and example fields stands for origin/main; live_example() fills it in,
# using HEAD~1 (or HEAD) when origin/main does not name a commit in this checkout.
GUIDES: dict[str, Guide] = {
    "rco": Guide(
        when=(
            "what do I need before editing these files?   rco map --for FILE...",
            "public contracts of a module                  rco tree --for PATH",
            "how the repo fits together                    rco forest",
            "what did this branch change in contracts?     rco diff BASE HEAD",
            "which tests can see this change?              rco tests BASE HEAD",
            "does my branch need an update against target? rco merge-check BRANCH --onto TARGET",
            "several branches: merge order and overlaps    rco merge-check --order B1 B2 --onto TARGET",
            "callers and tests of planned symbols          rco touch SYMBOL...",
            "do docs and code still agree?                 rco map --doc-sync",
            "lines worth a second look (candidates)        rco suspects [--diff BASE HEAD]",
            "per-commit token estimate of changed parts    rco baseline",
        ),
        examples=(
            "rco map --preload",
            "rco map --for src/rco/cli.py",
            "rco diff DEFAULT_BASE HEAD",
            "rco tests DEFAULT_BASE HEAD --list",
            "rco merge-check HEAD --onto DEFAULT_BASE",
        ),
        defaults=(
            "run `rco map --preload` once per checkout; a plain read fills the store lazily.",
            "SHA defaults to HEAD; BASE defaults to the merge-base of the default branch and HEAD.",
            "--repo defaults to . (the current git repository).",
        ),
        output=(FORMAT_RULE,),
        example="rco map --for src/rco/cli.py",
    ),
    "map": Guide(
        when=(
            "before editing files: `rco map --for FILE...` lists the owning modules, the imported "
            "modules and the signatures of the imported symbols those files name.",
            "find code by name: --get NAME, --search REGEX, --list [KIND|PATH].",
            "once per checkout: `rco map --preload` publishes HEAD to the store.",
            "docs and code consistency: `rco map --doc-sync` (--diff [BASE] scopes to a change, "
            "--strict exits 1 on drift); --doc-refs reports exact-name doc refs as JSON.",
            "external imports of each code file: `rco map --imports` (or --imports --for FILE...).",
        ),
        examples=(
            "rco map --preload",
            "rco map --for src/rco/cli.py src/rco/extract.py",
            "rco map --for src/rco/cli.py --format json",
            "rco map --get make_parser",
            "rco map --search '^parse'",
            "rco map --doc-sync --diff DEFAULT_BASE",
        ),
        defaults=(
            "SHA defaults to HEAD; --name defaults to main.",
            "--list, --search and --get print a JSON list; use one of them.",
            "--preload prints a Markdown summary of counts; --clear prints JSON.",
        ),
        output=(
            "with --for (and no --list/--search/--get/--doc-refs), or with --doc-sync or --doc-text: "
            "Markdown by default. otherwise JSON by default. --format, --md or --json overrides.",
        ),
        example="rco map --for src/rco/cli.py",
    ),
    "tree": Guide(
        when=("public contracts of a module: `rco tree --for PATH`; the whole Map (Trees) of a commit "
              "without --for.",),
        examples=("rco tree --for src/rco/cli.py", "rco tree HEAD --json"),
        defaults=("SHA defaults to HEAD.",),
        output=("Markdown by default (read whole); --json (or --format json) for JSON.",),
        example="rco tree --for src/rco/cli.py",
    ),
    "forest": Guide(
        when=("how the repo fits together: modules and the imports between them.",),
        examples=("rco forest", "rco forest HEAD --json"),
        defaults=("SHA defaults to HEAD.",),
        output=("Markdown by default (read whole); --json (or --format json) for JSON.",),
        example="rco forest",
    ),
    "diff": Guide(
        when=(
            "review a change: contract changes between two commits, and who calls them; run it "
            "before a raw git diff.",
            "uncommitted work: --staged (the index) or --worktree (tracked and untracked files).",
            "docs left behind by a changed contract: --stale-docs (--doc-text prints the spans).",
        ),
        examples=(
            "rco diff DEFAULT_BASE HEAD",
            "rco diff --worktree",
            "rco diff DEFAULT_BASE HEAD --stale-docs",
        ),
        defaults=(
            "BASE defaults to the merge-base of the default branch and HEAD; HEAD defaults to HEAD.",
            "with --staged or --worktree, BASE defaults to HEAD.",
        ),
        output=("Markdown by default (read whole); --json (or --format json) for JSON; --doc-text implies Markdown.",),
        example="rco diff DEFAULT_BASE HEAD",
    ),
    "tests": Guide(
        when=(
            "which tests can see this change: `rco tests BASE HEAD`.",
            "run exactly those tests: `pytest $(rco tests BASE HEAD --list)` when select is tests.",
            "select none: run no local pytest (a docs-only change no test reaches).",
            "select all: run the full suite; reasons names why (CI config, pyproject, fixtures).",
            "uncommitted edits: --worktree or --staged. one OS only: --os linux|windows|macos.",
            "skip a tree that already passed: --passed RECORD, with RECORD from `rco tests --record`.",
        ),
        examples=(
            "rco tests DEFAULT_BASE HEAD",
            "rco tests DEFAULT_BASE HEAD --list",
            "rco tests --worktree --list",
            "rco tests --os windows --list",
        ),
        defaults=(
            "BASE defaults to the merge-base of the default branch and HEAD; HEAD defaults to HEAD.",
            "without --cautious, only the tests that directly reach the change.",
        ),
        output=("compact Markdown by default: the totals, one page of the selected tests (page 1, 20 items), and a last line saying how many are not shown and how to list them (--page N, --limit N, --limit 0 or --all, --filter TEXT); --json (or --format json) for the complete selection, which scripts and CI read; --list prints one test per line as plain text, whatever --format says. --record prints the pass record as JSON unless Markdown is asked for.",),
        example="rco tests DEFAULT_BASE HEAD --list",
    ),
    "touch": Guide(
        when=("plan a change before a diff exists: callers, files and selected tests for a list of "
              "planned symbols.",),
        examples=("rco touch src/rco/cli.py:make_parser", "rco touch src/rco/cli.py:make_parser --list"),
        defaults=("SHA defaults to HEAD; give symbols or --from-file FILE.",),
        output=("Markdown by default (read whole before editing); --list prints one test node per line.",),
        example="rco touch src/rco/cli.py:make_parser",
    ),
    "merge-check": Guide(
        when=(
            "does my branch need a structural update against the target? `rco merge-check BRANCH --onto TARGET`.",
            "several open branches: --order B1 B2 ... gives a merge order, shared files and tests.",
            "claim time: --planned FILE hints which other cards' lists overlap; never blocks.",
            "it does not rebase, push or block; git tells whether text merges, rco whether contracts fit.",
        ),
        examples=(
            "rco merge-check HEAD --onto DEFAULT_BASE",
            "rco merge-check --order HEAD DEFAULT_BASE --onto DEFAULT_BASE",
        ),
        defaults=(
            "--onto defaults to the default branch (origin/HEAD, main or master); pass --onto HEAD "
            "on a detached checkout.",
            "--order needs two or more BRANCH.",
        ),
        output=("Markdown by default (read whole); --json (or --format json) for JSON.",),
        example="rco merge-check HEAD --onto DEFAULT_BASE",
    ),
    "suspects": Guide(
        when=("lines worth a second look: hidden code, backdoors, weakened checks; candidates, not a verdict.",
              "--diff reads only what a change adds."),
        examples=("rco suspects", "rco suspects --diff DEFAULT_BASE HEAD", "rco suspects --worktree --min-confidence high"),
        defaults=("--min-confidence defaults to medium; REV defaults to HEAD.",),
        output=("Markdown by default (read whole); --json (or --format json) for JSON.",),
        example="rco suspects --diff DEFAULT_BASE HEAD",
    ),
    "baseline": Guide(
        when=("does rco help on this repo? per-commit token estimate of the outlined changed parts, "
              "or --grep for grep+ctags (--grep and --tasks need universal-ctags installed).",),
        examples=("rco baseline", "rco baseline --last 3"),
        defaults=("--last defaults to 10 (all with --since or --pr); --max-files defaults to 50.",),
        output=("JSON by default (sliced by field or read by scripts); --md (or --format markdown) for Markdown.",),
        example="rco baseline",
    ),
    "verify": Guide(
        when=("check the map against captured real outputs: a SQL schema dump, an OpenAPI document, "
              "or saved `CMD --help` text.",),
        examples=("rco verify --schema tests/fixtures/sql_basic/db/schema.sql",),
        defaults=("SHA defaults to HEAD; give at least one of --schema, --openapi or --help-text.",),
        output=("JSON by default (sliced by field or read by scripts); --md (or --format markdown) for Markdown.",),
        example="rco verify --schema tests/fixtures/sql_basic/db/schema.sql",
    ),
    "fingerprint": Guide(
        when=("one hash per key of a function's output over a fixed corpus, for [[tests.fingerprint]] "
              "in rco.toml.",),
        examples=("rco fingerprint --call operator:concat --key a --generate 3",),
        defaults=("--seed defaults to 0; --max-pieces defaults to 40; --pieces-json defaults to [\"a\"].",),
        output=("JSON by default (sliced by field or read by scripts); --md (or --format markdown) for Markdown.",),
        example="rco fingerprint --call operator:concat --key a --generate 3",
    ),
    "init": Guide(
        when=("set up a repo: rco.toml, a CI report job, and with --agents the rco pointer in agent "
              "instruction files.",),
        examples=("rco init", "rco init --agents", "rco init --ci-tests"),
        defaults=("writes rco.toml and the CI workflow unless --no-config or --no-ci.",),
        output=("Markdown by default (read whole); --json (or --format json) for JSON.",),
        example="rco init --agents",
    ),
    "conform": Guide(
        when=("does the code still follow its modeled protocol? reads a declarative conformance.toml "
              "that maps each protocol to its model, code, invariants and tests; the manifest never runs commands.",
              "--base REV also reports manifest weakenings: a mode drop, a new bypass allowlist entry, a fingerprint change.",),
        examples=("rco conform", "rco conform --base DEFAULT_BASE", "rco conform --tier release", "rco conform check-ci",
                  "rco conform --log conform.log"),
        defaults=("manifest defaults to conformance.toml in --repo; every protocol is checked unless --protocol NAME.",
                  "modes: enforced (failures and tool errors fail), shadow (reported in the log only), legacy (skipped).",
                  "backend spin: runs spin, gcc and pan with fixed argv; defines = ['NAME=VALUE'] are model defines; "
                  "a check id pN sets -DPROP=N; expect = 'violation' requires a counterexample; kind = safety|liveness|auto.",
                  "--tier pr (default): with --base, only protocols changed since it, cached results reused; "
                  "--tier release: every protocol, no cache. A missing binary, crash, timeout or non-exhaustive search is tool_error.",
                  "check-ci: fails when CI path filters (workflow paths/paths-ignore or a selector job writing run=) miss a watched file; "
                  "[ci] workflows = [...] and jobs = [...] name where the filter lives.",
                  "backend tlc: runs TLC on the .tla model and its .cfg (a mutant .cfg resolves to the module beside or above it); "
                  "a check id naming an invariant is judged by the property TLC reports violated.",
                  "static checks: transition anchors resolve to code, enums, guards and state writes map to anchored symbols, "
                  "a pinned fingerprint matches the normalized code (formatting, comments and docstrings ignored), "
                  "an enforced protocol with code or state stores declares concurrency_tests or fault_tests, "
                  "and writes to state_stores outside anchored symbols fail unless bypass_allowlist names path or path::symbol with a reason; stale entries fail.",),
        output=("Markdown by default, failures only (protocol, file or symbol, expected vs actual); a clean run prints nothing. "
                "--json (or --format json) prints one object with failures and weakenings. The full log goes to --log FILE.",),
        example="rco conform --base DEFAULT_BASE",
    ),
    "mcp": Guide(
        when=("serve rco to agents over MCP on stdin/stdout (map --for, touch, tests, suspects).",),
        examples=("rco mcp", "rco mcp --stdio"),
        defaults=("--stdio is the default and only transport.",),
        output=("MCP JSON-RPC on stdout (not the Markdown or JSON report formats of the other commands).",),
        example="rco mcp --stdio",
    ),
}


def guide_for(name: str) -> Guide:
    """the Guide of a command name, or of `rco` for the top level or an unknown name."""
    return GUIDES.get(name, GUIDES["rco"])


def _resolves(repo: Path, rev: str) -> bool:
    from rco.core import gitread
    from rco.core.output import UsageError
    try:
        gitread.resolve(repo, rev)
        return True
    except (UsageError, OSError):
        return False


# one answer per resolved repo for this process: building the parser renders the
# epilog of every command, and each example asked git again whether origin/main resolves
# (about 77 git rev-parse spawns per rco run). git spawn is slow on windows, so the
# help-example tests spent about 10 minutes there.
_FALLBACK: dict[str, str | None] = {}


def fallback_base(repo: Path | None = None) -> str | None:
    """None when origin/main names a commit here; else a base that does: HEAD~1, or HEAD
    when HEAD has no parent. Help and error examples name origin/main, which a clone of
    one branch (no origin/main) does not have."""
    repo = Path(".") if repo is None else repo
    key = str(Path(repo).resolve())
    if key not in _FALLBACK:
        if _resolves(repo, "origin/main"):
            _FALLBACK[key] = None
        else:
            _FALLBACK[key] = "HEAD~1" if _resolves(repo, "HEAD~1") else "HEAD"
    return _FALLBACK[key]


def live_example(example: str, repo: Path | None = None) -> str:
    """example with each DEFAULT_BASE filled in: origin/main, or fallback_base() when
    origin/main is missing. Error examples also pass through here, so a literal origin/main
    the repair wrote or the caller typed gets the same fallback."""
    base = fallback_base(repo)
    example = example.replace("DEFAULT_BASE", "origin/main" if base is None else base)
    if base is not None:
        example = example.replace("origin/main", base)
    return example


def live_examples(name: str, repo: Path | None = None) -> tuple[str, ...]:
    """the examples of one help page as they run in this checkout."""
    return tuple(live_example(e, repo) for e in guide_for(name).examples)


def render_epilog(name: str, exit_note: str = "") -> str:
    """the epilog text: the exit codes (when the command has an exit note), then the guide."""
    g = guide_for(name)
    lines: list[str] = []
    if exit_note:
        lines += [f"exit codes: 0 ok; {exit_note}; 2 usage error; 3 internal error", ""]
    lines.append("when to use:")
    lines += [f"  {w}" for w in g.when]
    lines.append("examples:")
    lines += [f"  {e}" for e in live_examples(name)]
    lines.append("defaults:")
    lines += [f"  {d}" for d in g.defaults]
    lines.append("output:")
    lines += [f"  {o}" for o in g.output]
    if name == "rco":
        lines.append("  run 'rco <command> --help' for the when-to-use, examples and defaults of one command.")
    lines.append("errors:")
    lines.append("  a usage error keeps its first stderr line, then prints one JSON line with "
                 "valid_options, the closest match and an example fix.")
    return "\n".join(lines)


class HelpFormatter(argparse.RawDescriptionHelpFormatter):
    """keeps the epilog's examples and guidance on their own lines."""
