"""What every command shares: the repo, a commit that may not exist yet, the --for warning."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Protocol

from rco.core import gitread
from rco.core.output import Exit, note


class Command(Protocol):
    """A command's run: parsed arguments in, an exit code out (the report is emitted)."""

    def __call__(self, args: argparse.Namespace) -> Exit: ...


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
