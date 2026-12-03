"""Trees already tested green: `rco tests --record` and `rco tests --passed`.

CI should not rerun tests on a tree it already tested green. The key is
content, not how the change got there: a squash, rebase or merge commit,
a merge queue commit, or the push after a merge each has a git tree, and
two commits with the same tree run the same tests.

A record names a tree that passed, and how to rebuild it:

    rco-passed-<tree>[-<parent1>[-<parent2>]]

`rco tests --record` prints the record for HEAD (or the head argument):
its tree and its parents. A pull request run tests GitHub's merge commit,
which no branch keeps; its two parents (the base tip and the PR head)
let a later run rebuild that tree with `git merge-tree`. CI saves the
record after the tests pass, for example as an artifact name.

`rco tests BASE HEAD --passed RECORD...` reads records back:

- skip: a record's tree is HEAD's tree. Nothing changed since the tests
  passed, so nothing is selected (`select` is "none", `changed` is empty).
- incremental: no tree matches, but a record's tree is in the repo, or
  rebuilds from its parents to exactly that tree. The diff is taken from
  the nearest such tree (fewest changed paths) to HEAD, instead of from
  BASE. That is often no test at all.
- full: no record is usable (malformed, not in the repo, a rebuild that
  gives another tree). BASE..HEAD is used as without --passed.

A record must only be saved after the tests passed on that tree; rco
cannot check that. An unusable record never skips anything.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from rco.core import gitread
from rco.core.output import UsageError

PREFIX = "rco-passed-"
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_GIT_ENV = {"GIT_AUTHOR_NAME": "rco", "GIT_AUTHOR_EMAIL": "rco@invalid",
            "GIT_COMMITTER_NAME": "rco", "GIT_COMMITTER_EMAIL": "rco@invalid"}


@dataclass(frozen=True, slots=True)
class Record:
    tree: str
    parents: tuple[str, ...] = ()

    def name(self) -> str:
        return "-".join((PREFIX + self.tree, *self.parents))


@dataclass(frozen=True, slots=True)
class Passed:
    mode: str  # "skip", "incremental" or "full"
    tree: str  # the green tree used as base ("" for full)
    reason: str
    records: int  # how many records were given

    def to_obj(self) -> dict:
        return {"mode": self.mode, "tree": self.tree, "reason": self.reason,
                "records": self.records}


def parse(text: str) -> Record | None:
    """A record from its name, or None when it is not one."""
    body = text.strip()
    body = body[len(PREFIX):] if body.startswith(PREFIX) else body
    parts = body.split("-") if body else []
    if not parts or len(parts) > 3 or not all(_SHA.fullmatch(p) for p in parts):
        return None
    return Record(parts[0], tuple(parts[1:]))


def record(repo: Path, rev: str | None) -> Record:
    """The record for rev (default HEAD): its tree and its parents."""
    sha = gitread.resolve(repo, rev or "HEAD")
    line = _git(repo, "rev-list", "--parents", "-n", "1", sha)
    if line is None:
        raise UsageError(f"not a commit: {rev}")
    parents = tuple(line.split()[1:])
    tree = _git(repo, "rev-parse", "--verify", f"{sha}^{{tree}}") or ""
    return Record(tree.strip(), parents if len(parents) <= 2 else ())


def _git(repo: Path, *args: str) -> str | None:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       env={**gitread._env(), **_GIT_ENV})
    return p.stdout.strip() if p.returncode == 0 else None


def _is_tree(repo: Path, sha: str) -> bool:
    return _git(repo, "cat-file", "-e", f"{sha}^{{tree}}") is not None


def _usable_tree(repo: Path, rec: Record) -> str | None:
    """rec.tree when it is in the repo or rebuilds exactly from its two parents."""
    if _is_tree(repo, rec.tree):
        return rec.tree
    if len(rec.parents) != 2 or not all(_is_tree(repo, p) for p in rec.parents):
        return None
    out = _git(repo, "merge-tree", "--write-tree", *rec.parents)
    got = out.splitlines()[0].strip() if out else ""
    return rec.tree if got == rec.tree else None


def _distance(repo: Path, tree: str, head_tree: str) -> int:
    out = _git(repo, "diff-tree", "-r", "--name-only", "--no-renames", tree, head_tree)
    return len(out.splitlines()) if out is not None else 1 << 30


def choose(repo: Path, head: str, texts: Sequence[str]) -> Passed:
    """The green tree to diff from, for HEAD, from the given records."""
    head_tree = _git(repo, "rev-parse", "--verify", f"{head}^{{tree}}") or ""
    recs = [r for r in (parse(t) for t in texts) if r is not None]
    n = len(texts)
    if not recs:
        return Passed("full", "", "no usable --passed record", n)
    for r in recs:
        if r.tree == head_tree:
            return Passed("skip", r.tree, "HEAD's tree already passed", n)
    usable = sorted({t for t in (_usable_tree(repo, r) for r in recs) if t},
                    key=lambda t: (_distance(repo, t, head_tree), t))
    if not usable:
        return Passed("full", "", "no --passed tree is in the repo or rebuilds from its parents", n)
    return Passed("incremental", usable[0],
                  f"selecting from the nearest green tree {usable[0][:12]}", n)


@dataclass(frozen=True)
class RecordReport:
    rec: Record

    def to_obj(self) -> dict:
        return {"schema": "rco.tests.record/1", "record": self.rec.name(),
                "tree": self.rec.tree, "parents": list(self.rec.parents)}

    def to_markdown(self) -> str:
        return self.rec.name() + "\n"

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.OK
