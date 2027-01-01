"""What every command shares: Command, ReportCommand, the repo, a commit that may not exist yet, the --for warning."""
from __future__ import annotations

import argparse
import contextvars
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from rco.core import gitread
from rco.core.output import Exit, emit, note


class _Run(Protocol):
    """A command's run: parsed arguments in, an exit code out (the report is emitted)."""

    def __call__(self, args: argparse.Namespace) -> Exit: ...


@dataclass(frozen=True)
class Spec:
    """One command: its name ("map", "baseline"), its help line, the parser of its own
    arguments (built with its own `prog` and add_help=False, so rco.cli can take it as a parent)
    and its run. A command's arguments sit beside its run, and rco.cli only routes."""

    name: str
    help: str
    parser: Callable[[], argparse.ArgumentParser]
    run: _Run
    exit_note: str = ""  # what exit 1 means; shown in --help and on stderr after an exit 1


class _GivenFormat(argparse.Action):
    """The shared --format action and its --md / --json shorthands, plus format_given=True
    once one of them is on the command line. Two of them that ask for different formats
    are a usage error; the same format twice is fine."""

    SHORTHAND = {"--md": "markdown", "--json": "json"}

    def __call__(self, parser, namespace, values, option_string=None):
        fmt = self.SHORTHAND.get(option_string) or ("markdown" if values == "md" else values)
        asked = getattr(namespace, "format_flags", ())
        if asked and namespace.format != fmt:
            parser.error(f"{option_string} conflicts with {asked[-1]}: they ask for different "
                         "output formats; pass one of --format, --md or --json")
        setattr(namespace, self.dest, fmt)
        namespace.format_given = True
        namespace.format_flags = (*asked, option_string)


class Command:
    """A command: subclasses add or override flags; --repo, --format and --out come from here.

    Instances hold no state: the class is read-only after import, so two runs
    (or two workers) can share one instance. Per-run data lives on the parsed
    arguments and in the event ContextVar.
    """

    name: str = ""
    help: str = ""
    shared: bool = True  # --repo, --format, --out
    default_format: str = "json"  # slicing and script commands; agent-read commands set "markdown"
    exit_note: str = ""  # what exit 1 means when it is a result, not an error (cards 1539, 1540)

    def add_arguments(self, p: argparse.ArgumentParser) -> None:
        """A subclass adds its own flags, before the shared ones so help order stays the same."""

    def add_shared(self, p: argparse.ArgumentParser) -> None:
        """The flags every report command takes; a subclass may override or skip them."""
        if not self.shared:
            return
        p.add_argument("--repo", default=".", help="git repository (default: .)")
        p.add_argument("--format", action=_GivenFormat, type=str.lower, choices=("markdown", "md", "json"),
                       default=self.default_format,
                       help=f"output format (default: {self.default_format}); md is markdown")
        short = p.add_mutually_exclusive_group()
        short.add_argument("--md", dest="format", nargs=0, action=_GivenFormat,
                           help="same as --format markdown")
        short.add_argument("--json", dest="format", nargs=0, action=_GivenFormat,
                           help="same as --format json")
        p.set_defaults(format_given=False)
        p.add_argument("--out", type=Path, default=None, help="write the report to FILE")

    def parser(self) -> argparse.ArgumentParser:
        p = argparse.ArgumentParser(prog=f"rco {self.name}", add_help=False)
        self.add_arguments(p)
        self.add_shared(p)
        return p

    def run(self, args: argparse.Namespace) -> Exit:
        raise NotImplementedError

    def spec(self) -> Spec:
        return Spec(self.name, self.help, self.parser, self._run_once, self.exit_note)

    def _run_once(self, args: argparse.Namespace) -> Exit:
        """run inside one memo.scope(), so gitread reads each blob from git at most once
        per run, whichever module asks for it (card 1574)."""
        from rco.core import budget, memo
        budget.clear()
        with memo.scope():
            return self.run(args)


class ReportCommand(Command):
    """A command whose run is: build one report and emit it."""

    def report(self, args: argparse.Namespace) -> object:
        raise NotImplementedError

    def run(self, args: argparse.Namespace) -> Exit:
        return self.emit(self.report(args), args.format, args.out)

    def emit(self, report: object, fmt, out: Path | None) -> Exit:
        """Emit the report; after an exit 1, say on stderr what it means (exit_note)."""
        code = emit(report, fmt, out)
        if code == Exit.FINDINGS and self.exit_note:
            note(f"{self.name}: {self.exit_note}")
        return code


def repo_of(args: argparse.Namespace) -> Path:
    return Path(args.repo)


def resolve_sha(repo: Path, rev: str) -> str | None:
    """Commit SHA, or None when rev is HEAD and the repo has no commits yet."""
    if rev == "HEAD" and not gitread.has_commit(repo, "HEAD"):
        return None
    return gitread.resolve(repo, rev)


def warn_unmatched_for(repo: Path, sha: str | None, for_paths: list[str] | None) -> None:
    """A typo in --for must not look like success; print a warning on stderr."""
    from rco.core import modules
    missed = modules.unmatched_for(repo, sha, for_paths)
    if missed:
        note("no module owns the --for paths: " + ", ".join(missed))


_event: contextvars.ContextVar[dict | None] = contextvars.ContextVar("rco_event", default=None)


def set_event(fields: dict | None) -> None:
    """Fields a command adds to its events line (card 1351). Per-run, not process-global."""
    _event.set(fields)


def take_event() -> dict | None:
    """The fields set by this run, once; the next run starts clean."""
    got = _event.get()
    _event.set(None)
    return got

# the CLI help guides and self-correcting usage errors live in rco.core.clihelp; rco.cli reaches
# them through here, because rco.cli imports only the commands and the output helpers.
from rco.core.clihelp import errors, guide  # noqa: E402,F401
