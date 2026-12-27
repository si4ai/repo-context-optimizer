"""Read a commit from the git object store (tree-contract section 5).

Never the working tree, so a dirty checkout cannot change the output. The
one way in is `snapshot`, which turns the index or the working tree into a
commit object first, so every reader still sees a commit.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from rco.core import textio
from rco.core.output import UsageError

LFS_MAGIC = b"version https://git-lfs.github.com/spec/v1"
MODE_SUBMODULE = "160000"
MODE_SYMLINK = "120000"


@dataclass(frozen=True, slots=True)
class Entry:
    path: str
    mode: str
    blob: str


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(repo: Path, *args: str, stdin: bytes | None = None,
         env: dict[str, str] | None = None) -> bytes:
    cmd = ["git", "-C", str(repo), "-c", "core.quotepath=off", *args]
    p = subprocess.run(cmd, input=stdin, capture_output=True, env={**_env(), **(env or {})})
    if p.returncode != 0:
        err = textio.decode_outside(p.stderr).strip().splitlines()
        raise UsageError(f"git {args[0]} failed: {err[0] if err else p.returncode}")
    return p.stdout


def has_commit(repo: Path, rev: str = "HEAD") -> bool:
    """True when rev names a commit (a repo with no commits has no HEAD)."""
    p = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=off",
         "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
        capture_output=True, env=_env())
    return p.returncode == 0


def resolve(repo: Path, rev: str) -> str:
    try:
        out = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    except UsageError:
        raise UsageError(f"not a commit: {rev}") from None
    return textio.decode_outside(out).strip()


def ls_tree(repo: Path, sha: str) -> tuple[Entry, ...]:
    """The entries at sha. Cached inside memo.scope(); uncached otherwise (card 1373)."""
    from rco.core import memo
    key = (str(Path(repo).resolve()), sha)
    return memo.cached("ls_tree", key, lambda: _ls_tree(repo, sha))


def _ls_tree(repo: Path, sha: str) -> tuple[Entry, ...]:
    out = _git(repo, "ls-tree", "-r", "-z", "--full-tree", sha)
    entries = []
    for rec in out.split(b"\0"):
        if not rec:
            continue
        meta, path = rec.split(b"\t", 1)
        mode, _typ, oid = textio.decode_outside(meta).split(" ")
        entries.append(Entry(path=textio.decode_outside(path), mode=mode, blob=oid))
    return tuple(sorted(entries, key=lambda e: e.path))


def read_blobs(repo: Path, blobs: Iterable[str]) -> dict[str, bytes]:
    """Bytes for each blob id. Cached per id inside memo.scope() (card 1373)."""
    want = sorted(set(blobs))
    if not want:
        return {}
    from rco.core import memo
    if not memo.active():
        return _read_blobs(repo, want)
    got: dict[str, bytes] = {}
    missing: list[str] = []
    for oid in want:
        if memo.has("blob", oid):
            got[oid] = memo.cached("blob", oid, lambda: b"")
        else:
            missing.append(oid)
    if missing:
        fetched = _read_blobs(repo, missing)
        for oid, data in fetched.items():
            memo.store("blob", oid, data)
            got[oid] = data
    return got


# every blob id the process asked git for, in order: the reader count
# (GitSource.BLOB_READS is this list; tests/test_reader_guard.py guards the readers)
BLOB_READS: list[str] = []
_BLOB_LOCK = threading.Lock()


def _read_blobs(repo: Path, want: list[str]) -> dict[str, bytes]:
    with _BLOB_LOCK:
        BLOB_READS.extend(want)
    out = _git(repo, "cat-file", "--batch", stdin=textio.key_bytes("\n".join(want) + "\n"))
    got: dict[str, bytes] = {}
    i = 0
    for oid in want:
        nl = out.index(b"\n", i)
        header = textio.decode_outside(out[i:nl]).split(" ")
        if len(header) != 3:
            raise UsageError(f"missing blob {oid}")
        size = int(header[2])
        got[oid] = out[nl + 1: nl + 1 + size]
        i = nl + 1 + size + 1
    return got


SNAPSHOTS = ("staged", "worktree")
_SNAP_ENV = {"GIT_AUTHOR_NAME": "rco", "GIT_AUTHOR_EMAIL": "rco@localhost",
             "GIT_COMMITTER_NAME": "rco", "GIT_COMMITTER_EMAIL": "rco@localhost",
             "GIT_AUTHOR_DATE": "@0 +0000", "GIT_COMMITTER_DATE": "@0 +0000"}


def snapshot(repo: Path, which: str) -> str:
    """A commit object for the index ("staged") or the working tree ("worktree").

    "worktree" is what `git add -A` would stage: tracked changes plus
    untracked files that are not ignored. It is built in a temporary copy of
    the index, so the real index is never touched. The commit has HEAD as
    its parent (none in a repo with no commits) and fixed author, committer
    and dates, so the same content gives the same SHA. Only loose objects are
    written; no ref moves.
    """
    if which not in SNAPSHOTS:
        raise UsageError(f"unknown snapshot {which!r}")
    try:
        parent = ["-p", resolve(repo, "HEAD")]
    except UsageError:
        parent = []
    if which == "staged":
        tree = textio.decode_outside(_git(repo, "write-tree")).strip()
    else:
        index = Path(textio.decode_outside(
            _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "index")).strip())
        with tempfile.TemporaryDirectory(prefix="rco-index-") as tmp:
            tmp_index = Path(tmp) / "index"
            if index.exists():
                shutil.copyfile(index, tmp_index)
            env = {"GIT_INDEX_FILE": str(tmp_index)}
            _git(repo, "add", "-A", "--", ".", env=env)
            tree = textio.decode_outside(_git(repo, "write-tree", env=env)).strip()
    msg = textio.key_bytes(f"rco {which} snapshot\n")
    return textio.decode_outside(_git(repo, "commit-tree", tree, *parent, stdin=msg, env=_SNAP_ENV)).strip()


def merge_base(repo: Path, a: str, b: str) -> str:
    return textio.decode_outside(_git(repo, "merge-base", a, b)).strip()


def merge_conflicts(repo: Path, ours: str, theirs: str) -> tuple[str, ...]:
    """Files git leaves conflicted when merging theirs into ours, () when it merges
    cleanly: `git merge-tree --write-tree`, so a file both sides changed in
    different places is no conflict. Nothing is written to a ref or the work tree."""
    cmd = ["git", "-C", str(repo), "-c", "core.quotepath=off", "merge-tree", "--write-tree",
           "--name-only", "--no-messages", "-z", ours, theirs]
    p = subprocess.run(cmd, capture_output=True, env=_env())
    if p.returncode == 0:
        return ()
    if p.returncode != 1:
        err = textio.decode_outside(p.stderr).strip().splitlines()
        raise UsageError(f"git merge-tree failed: {err[0] if err else p.returncode}")
    names = p.stdout.split(b"\0")[1:]
    return tuple(sorted({textio.decode_outside(n) for n in names if n}))


ONTO_HINT = "; pass --onto TARGET, for example --onto HEAD to check against the checked-out commit"


def default_branch(repo: Path, hint: str = "") -> str:
    """origin/HEAD, main or master; else a usage error ending in hint (card 1542: --onto)."""
    try:
        ref = textio.decode_outside(_git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")).strip()
        return ref.removeprefix("refs/remotes/")
    except UsageError:
        pass
    for name in ("main", "master"):
        try:
            resolve(repo, name)
            return name
        except UsageError:
            continue
    raise UsageError("no default branch: no origin/HEAD, main or master" + hint)


def worktree_differs(repo: Path, sha: str) -> tuple[str, ...]:
    """Paths where the working tree differs from sha: tracked changes plus untracked files.

    Untracked files honour the standard excludes (.gitignore, info/exclude).
    rco's own state directory .rco/ (cache, shadow logs) never counts, even in
    a repo whose .gitignore does not list it. Sorted, unique.
    """
    from rco.core import memo
    return memo.cached("worktree_differs", (str(Path(repo).resolve()), sha),
                       lambda: _worktree_differs(repo, sha))


def _worktree_differs(repo: Path, sha: str) -> tuple[str, ...]:
    out = _git(repo, "diff", "--name-only", "-z", "--no-renames", sha)
    new = _git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    paths = (textio.decode_outside(p) for p in (*out.split(b"\0"), *new.split(b"\0")) if p)
    return tuple(sorted({p for p in paths if not _own_state(p)}))


def _own_state(path: str) -> bool:
    """Whether path is rco's own state directory .rco/ or a file in it."""
    return path == ".rco" or path.startswith(".rco/")


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def diff_lines(repo: Path, base: str, head: str) -> dict[str, tuple[tuple[int, ...], tuple[tuple[int, str], ...]]]:
    """path -> (added line numbers at head, removed (line number at base, text)) between two commits.

    One `git diff -U0` with no renames, so a moved file is a removal plus an addition. A
    binary file has no entry. Reads git objects only (card 1466)."""
    out = textio.decode_outside(_git(repo, 'diff', '-U0', '--no-renames', '--no-color', '--no-ext-diff', '--src-prefix=a/', '--dst-prefix=b/', base, head))
    got: dict[str, tuple[list[int], list[tuple[int, str]]]] = {}
    cur: tuple[list[int], list[tuple[int, str]]] | None = None
    header = False
    old = new = 0
    for ln in out.split("\n"):
        if ln.startswith("diff --git "):
            cur, header = None, True
        elif header and ln.startswith("--- "):
            if ln != "--- /dev/null":
                cur = got.setdefault(ln[6:], ([], []))
        elif header and ln.startswith("+++ "):
            if ln != "+++ /dev/null":
                cur = got.setdefault(ln[6:], ([], []))
        elif (m := _HUNK.match(ln)) and cur is not None:
            header = False
            old, new = int(m.group(1)), int(m.group(3))
        elif not header and cur is not None and ln.startswith("+"):
            cur[0].append(new)
            new += 1
        elif not header and cur is not None and ln.startswith("-"):
            cur[1].append((old, ln[1:]))
            old += 1
    return {p: (tuple(a), tuple(r)) for p, (a, r) in got.items()}


def commits_behind(repo: Path, sha: str, head: str) -> int | None:
    """Commits in sha..head, or None when sha is not an ancestor of head."""
    from rco.core.update import is_ancestor
    if not is_ancestor(repo, sha, head):
        return None
    return int(textio.decode_outside(_git(repo, "rev-list", "--count", f"{sha}..{head}")).strip())
