"""Trees already tested green: `rco tests --record` and `rco tests --passed`.

CI should not rerun tests on a tree it already tested green. The key is
content, not how the change got there: a squash, rebase or merge commit,
a merge queue commit, or the push after a merge each has a git tree, and
two commits with the same tree run the same tests.

A record names a tree that passed, how to rebuild it, and the environment
it passed in (rco.ci.env, card 1422):

    rco-passed-<tree>[-<parent1>[-<parent2>]]-env<digest>

`rco tests --record` prints the record for HEAD (or the head argument):
its tree, its parents and this run's environment digest (`envnone` when
the environment is not detected; the JSON lists each component). A pull request run tests GitHub's merge commit,
which no branch keeps; its two parents (the base tip and the PR head)
let a later run rebuild that tree with `git merge-tree`. CI saves the
record after the tests pass, for example as an artifact name.

`rco tests BASE HEAD --passed RECORD...` reads records back. Only records
with this run's environment digest count: a pass on Python 3.11 says
nothing about 3.13, so a record from another environment, a record with no
env part (rco 0.1.x), and any record when this environment is not detected
all give `full`. Among the records that count:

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

A run that selected tests with the direct set (the default of `rco tests`)
did not run every test that could fail, so its tree is not a full pass. Its
record ends in `-narrowed`: it still skips a run on the same tree, but no
later selection starts from it (no `incremental`), because the tests it
left out would then never run for the diff before it. A run of every test,
or of the `--cautious` selection, records a full pass.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from rco.ci.env import Env, detect
from rco.core import gitread, textio
from rco.core.output import UsageError

PREFIX = "rco-passed-"
NARROWED = "-narrowed"
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_GIT_ENV = {"GIT_AUTHOR_NAME": "rco", "GIT_AUTHOR_EMAIL": "rco@invalid",
            "GIT_COMMITTER_NAME": "rco", "GIT_COMMITTER_EMAIL": "rco@invalid"}


_ENV = re.compile(r"env([0-9a-f]{16}|none)")


@dataclass(frozen=True, slots=True)
class Record:
    tree: str
    parents: tuple[str, ...] = ()
    env: str = ""  # the env digest, "none" when not detected, "" for a 0.1.x record
    narrowed: bool = False  # only the direct set ran: not a full pass

    def name(self) -> str:
        base = "-".join((PREFIX + self.tree, *self.parents, *((f"env{self.env}",) if self.env else ())))
        return base + NARROWED if self.narrowed else base


@dataclass(frozen=True, slots=True)
class Passed:
    mode: str  # "skip", "incremental" or "full"
    tree: str  # the green tree used as base ("" for full)
    reason: str
    records: int  # how many records were given
    env: str | None = None  # this run's env digest (None: not detected)

    def to_obj(self) -> dict:
        return {"mode": self.mode, "tree": self.tree, "reason": self.reason,
                "records": self.records, "env": self.env}


def parse(text: str) -> Record | None:
    """A record from its name, or None when it is not one."""
    body = text.strip()
    body = body[len(PREFIX):] if body.startswith(PREFIX) else body
    narrowed = body.endswith(NARROWED)
    body = body.removesuffix(NARROWED)
    parts = body.split("-") if body else []
    m = _ENV.fullmatch(parts[-1]) if parts else None
    env = m.group(1) if m else ""
    if m:
        parts = parts[:-1]
    if not parts or len(parts) > 3 or not all(_SHA.fullmatch(p) for p in parts):
        return None
    return Record(parts[0], tuple(parts[1:]), env, narrowed)


def record(repo: Path, rev: str | None, env: "Env | None" = None, narrowed: bool = False) -> Record:
    """The record for rev (default HEAD): its tree, its parents and the
    environment (default: detected now, rco.ci.env.detect). narrowed: only the
    direct set ran (see the module docstring)."""
    sha = gitread.resolve(repo, rev or "HEAD")
    if env is None:
        env = detect(repo, sha)
    line = _git(repo, "rev-list", "--parents", "-n", "1", sha)
    if line is None:
        raise UsageError(f"not a commit: {rev}")
    parents = tuple(line.split()[1:])
    tree = _git(repo, "rev-parse", "--verify", f"{sha}^{{tree}}") or ""
    return Record(tree.strip(), parents if len(parents) <= 2 else (), env.tag, narrowed)


def record_report(repo: Path, rev: str, snapshot: str | None, passed: Sequence[str] | None,
                  full: bool) -> "RecordReport":
    """`rco tests --record`: the record for rev. It is narrowed (see the module docstring)
    unless full: every test passed on the tree, or the run was --cautious (also `[tests]
    cautious = true`)."""
    from rco.core import config
    if snapshot or passed is not None:
        raise UsageError("--record takes no --passed, --staged or --worktree")
    env = detect(repo, rev)
    return RecordReport(record(repo, rev, env, narrowed=not (full or config.load(repo).tests_cautious)), env)


def _git(repo: Path, *args: str) -> str | None:
    p = textio.run_outside(["git", "-C", str(repo), *args],
                       env={**gitread._env(), **_GIT_ENV})
    return textio.decode_outside(p.stdout).strip() if p.returncode == 0 else None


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


def choose(repo: Path, head: str, texts: Sequence[str], env: Env | None = None) -> Passed:
    """The green tree to diff from, for HEAD, from the given records that
    passed in this environment (default: detected now)."""
    if env is None:
        env = detect(repo, head)
    head_tree = _git(repo, "rev-parse", "--verify", f"{head}^{{tree}}") or ""
    parsed = [r for r in (parse(t) for t in texts) if r is not None]
    n, digest = len(texts), env.digest
    if not parsed:
        return Passed("full", "", "no usable --passed record", n, digest)
    if digest is None:
        return Passed("full", "", "environment not detected (" + ", ".join(env.undetected)
                      + "); no record skips here", n, digest)
    recs = [r for r in parsed if r.env == digest]
    if not recs:
        return Passed("full", "", f"no --passed record has this environment (env{digest})", n,
                      digest)
    for r in recs:
        if r.tree == head_tree:
            return Passed("skip", r.tree, "HEAD's tree already passed in this environment", n,
                          digest)
    full = [r for r in recs if not r.narrowed]
    if not full:
        return Passed("full", "", "only narrowed records (the direct set ran, not every test); "
                      "none skips here", n, digest)
    usable = sorted({t for t in (_usable_tree(repo, r) for r in full) if t},
                    key=lambda t: (_distance(repo, t, head_tree), t))
    if not usable:
        return Passed("full", "", "no --passed tree is in the repo or rebuilds from its parents",
                      n, digest)
    return Passed("incremental", usable[0],
                  f"selecting from the nearest green tree {usable[0][:12]}", n, digest)


@dataclass(frozen=True)
class RecordReport:
    rec: Record
    env: Env | None = None

    def to_obj(self) -> dict:
        obj = {"schema": "rco.tests.record/2", "record": self.rec.name(),
               "tree": self.rec.tree, "parents": list(self.rec.parents),
               "narrowed": self.rec.narrowed}
        if self.env is not None:
            obj["env"] = self.env.to_obj()
        return obj

    def to_markdown(self) -> str:
        return self.rec.name() + "\n"

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.OK
