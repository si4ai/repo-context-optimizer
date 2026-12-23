"""rco map --imports: the normalized external imports of each code file (card 1623).

An external import is a package, crate, module or namespace head a file imports that no file of
the repo answers to (rco.lang.<language>, picked through rco.registry): 'fastapi', 'jwt',
'net/http', 'io.jsonwebtoken'. Each language's rule reads the same scanned code its edge rule
reads, so a file is read at most once per run, and not at all when the facts store holds its
names by blob id. The names are not in the default map: they are an extra view, JSON to slice
by file, or compact Markdown (one line per file) with --for.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rco.core.output import Exit

SCHEMA = "rco.externals/1"


@dataclass(frozen=True)
class ExternalsReport:
    """Path -> sorted external names, for the files that have any."""

    sha: str
    files: dict[str, tuple[str, ...]]
    notes: tuple[str, ...] = ()

    def to_obj(self) -> dict:
        obj: dict = {"schema": SCHEMA, "sha": self.sha, "files": {p: list(v) for p, v in self.files.items()}}
        if self.notes:
            obj["notes"] = list(self.notes)
        return obj

    def to_markdown(self) -> str:
        out = [f"# rco map --imports  (SHA={self.sha[:12]}, files={len(self.files)})", ""]
        out += [f"note: {n}" for n in self.notes]
        out += [f"{p}: {', '.join(v)}" for p, v in self.files.items()]
        return "\n".join(out).rstrip("\n") + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def report(repo: Path, sha: str | None, for_paths: list[str] | None) -> ExternalsReport:
    """The external imports of the --for files, or of every code file with a rule, at sha."""
    from rco.core import diff, gitread, imports
    if sha is None:
        return ExternalsReport("", {}, ("no commits",))
    sources = diff.code_sources(repo, gitread.ls_tree(repo, sha))
    paths = sorted(sources)
    only = None if not for_paths else set(for_paths) & set(sources)
    notes = tuple(f"no such code file: {p}" for p in sorted(set(for_paths or ()) - set(sources)))
    got = imports.file_externals(paths, sources, only)
    return ExternalsReport(sha, {p: v for p, v in sorted(got.items()) if v}, notes)
