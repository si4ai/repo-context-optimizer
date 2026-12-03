"""What C# tests depend on beyond the tree (card 1422).

projects: NuGet keeps packages.lock.json beside each project file, so the
tree keys the resolved set only when every project has its own lock; the
root's lock, or one project's, does not stand in for another's.

resolved (TestEnv.installed_probe): with no lock for some project, `dotnet restore` resolves the set
the tests will build against (floating versions included) and
`dotnet list package --include-transitive --format json` (SDK 7.0.200 and
later) reads it back from the restore output: each project, framework,
package and resolved version. One solution file at the root is restored and
listed as a whole; otherwise each project is. A restore or list that fails
or reports a problem is not detected.
"""
from __future__ import annotations

import json
import posixpath
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

Run = Callable[[Sequence[str]], "bytes | None"]

PROJECT_SUFFIXES = (".csproj", ".fsproj", ".vbproj")
SOLUTION_SUFFIXES = (".sln", ".slnx")


def _project_files(paths: Sequence[str]) -> list[str]:
    from rco.ci.env import _NOT_SOURCE
    return sorted(p for p in paths if p.endswith(PROJECT_SUFFIXES)
                  and not _NOT_SOURCE.intersection(PurePosixPath(p).parts[:-1]))


def projects(paths: Sequence[str]) -> set[str]:
    """The NuGet project directories of a tree ('' is the root)."""
    return {posixpath.dirname(p) for p in _project_files(paths)}


def resolved(top: Path, run: Run, paths: Sequence[str]) -> bytes | None:
    """Every project's restored packages, or None (not detected)."""
    found = _project_files(paths)
    if not found:
        return None
    slns = [p for p in paths if "/" not in p and p.endswith(SOLUTION_SUFFIXES)]
    targets = slns if len(slns) == 1 else found
    out = []
    for t in targets:
        if run(["dotnet", "restore", t]) is None:
            return None
        listed = run(["dotnet", "list", t, "package", "--include-transitive", "--format", "json"])
        if listed is None:
            return None
        try:
            data = json.loads(listed.partition(b"\0")[0])
        except ValueError:
            return None
        if data.get("problems") or not isinstance(data.get("projects"), list):
            return None
        out.append(json.dumps(data["projects"], sort_keys=True).encode())
    return b"\n".join(out)
