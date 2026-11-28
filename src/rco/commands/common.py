"""What every command shares: its Spec, the repo, a commit that may not exist yet, the --for warning."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from rco.core import gitread
from rco.core.output import Exit, note


class Command(Protocol):
    """A command's run: parsed arguments in, an exit code out (the report is emitted)."""

    def __call__(self, args: argparse.Namespace) -> Exit: ...


@dataclass(frozen=True)
class Spec:
    """One command: its name ("pack", "metrics measure"), its help line, the parser of its own
    arguments (built with its own `prog` and add_help=False, so rco.cli can take it as a parent)
    and its run. A command's arguments sit beside its run, and rco.cli only routes."""

    name: str
    help: str
    parser: Callable[[], argparse.ArgumentParser]
    run: Command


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


_event: dict | None = None


def set_event(fields: dict | None) -> None:
    """Fields a command adds to its events line (card 1351)."""
    global _event
    _event = fields


def take_event() -> dict | None:
    """The fields set by this run, once; the next run starts clean."""
    global _event
    got, _event = _event, None
    return got
