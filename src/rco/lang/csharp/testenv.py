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

probe: the `probe:csharp` component (card 1442). DOTNET_ROOT names the .NET
install the host uses, which need not be the `dotnet` first on PATH: that
install's `dotnet --version` (the SDK it resolves, after global.json) and
`dotnet --list-sdks` are read. A DOTNET_ROOT that holds no runnable `dotnet`
is not detected. With DOTNET_ROOT unset the value is fixed: PATH's `dotnet` is
read by the `cmd:dotnet` components.
"""
from __future__ import annotations

import json
import os
import posixpath
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[Sequence[str]], "bytes | None"]

PROJECT_SUFFIXES = (".csproj", ".fsproj", ".vbproj")
SOLUTION_SUFFIXES = (".sln", ".slnx")


def probe(top: Path, run: Run) -> bytes | None:
    """The SDKs of the install DOTNET_ROOT names, or None when it cannot be run."""
    root = os.environ.get("DOTNET_ROOT", "")
    if not root:
        return b"DOTNET_ROOT unset"
    exe = os.path.join(root, "dotnet")
    out = []
    for args in (["--version"], ["--list-sdks"]):
        got = run([exe, *args])
        if got is None:
            return None  # a DOTNET_ROOT rco cannot run: not detected
        out.append(textio.key_bytes(" ".join(args)) + b"\n" + got)
    return b"\1".join(out)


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
        out.append(textio.key_bytes(json.dumps(data["projects"], sort_keys=True)))
    return b"\n".join(out)
