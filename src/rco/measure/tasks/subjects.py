from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from rco.ci.affected import is_code, is_test
from rco.core import canon, gitread, textio
from rco.core.diff import changed_paths
from rco.measure import baseline
from rco.measure.metrics import _regular

from .inputs import _git

@dataclass(frozen=True)
class Subject:
    sha: str
    parent: str
    code: list[str]
    tests: list[str]


def _candidates(repo: Path, max_files: int) -> list[Subject]:
    """The newest 60 code commits with a parent, each with its changed code and test files."""
    found = []
    for sha, parent in baseline._code_commits(repo, 60):
        if parent is None:
            continue
        head_e, base_e = gitread.ls_tree(repo, sha), gitread.ls_tree(repo, parent)
        tree = _regular(head_e)
        ch = [p for p in changed_paths(base_e, head_e) if p in tree]
        code = [p for p in ch if is_code(p) and not is_test(p)]
        tests = [p for p in ch if is_test(p)]
        if code and len(code) + len(tests) <= max_files:
            found.append(Subject(sha, parent, code, tests))
    return found


def _pick_commit(cands: list[Subject]) -> Subject | None:
    """Newest commit that also changes a test file, else the newest."""
    return next((c for c in cands if c.tests), cands[0] if cands else None)


def _pick_pair(repo: Path) -> tuple[str, str, str] | None:
    """(branch tip, other tip, their merge-base): second parents of recent merge commits,
    the newest pair where neither contains the other."""
    rc, out = _git(repo, "log", "--merges", "-n", "40", "--format=%H %P")
    tips: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] not in tips:
            tips.append(parts[2])
    for i, a in enumerate(tips):
        for b in tips[i + 1:]:
            rc, mb = _git(repo, "merge-base", a, b)
            mb = mb.strip()
            if rc == 0 and mb and mb not in (a, b):
                return a, b, mb
    return None
