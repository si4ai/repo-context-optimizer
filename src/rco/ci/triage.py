"""rco merge-check: --onto and the uses of this PR's changes (Phase 5; cards 1189, 1397).

Hints only. Neither command rebases, merges, pushes or writes a ref; both
read the git object store through gitread and rco diff.

merge-check BRANCH... --onto TARGET (the `onto` part)
    Upstream changes are the contract diff merge-base(TARGET, BRANCH) ->
    TARGET. A branch is clean when `git merge-tree --write-tree` merges it
    onto TARGET with no conflicted file (a file both sides changed in
    different places is no conflict; card 1407) and none of its changed
    code files references a changed symbol. Otherwise it gets a structural
    brief. Exit 1 when any brief is emitted.

merge-check OTHER... [--base BASE] [--head HEAD] (the `uses` part)
    The cross-PR contract notice: this PR's contract changes, listed once,
    and, per other open branch, the files it changed that use one of those
    contracts and the files changed on both sides. The wording is a hint about the PR's own changes, not an upstream structural brief.
    It names branches (PRs), never desks: mapping a PR to a desk needs a
    per-desk GitHub identity (see the mail backend in the README).
    Always exit 0, so a CI job running it stays a visible hint, not a block.
    Its per-branch `uses_changes` is not a merge verdict; `onto.clean` is.

References come from rco.core.refs, the qualified index rco diff uses: Python,
JS/TS, Go, Rust, shell and PowerShell, each resolved to the changed
symbol's file and qualname, never by bare name. A CLI, SQL or route change
is seen through file overlap, not callers.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from rco.core import build, diff, gitread, refs
from rco.core.output import Exit, UsageError

# 0.1.9 names: one command, rco merge-check; its two parts are --onto and the uses
# of this PR's changes (--base/--head). The old triage and notice names are gone.
SCHEMA_TRIAGE = "rco.merge-check.onto/1"
SCHEMA_NOTICE = "rco.merge-check.uses/1"
SCHEMA_MERGE_CHECK = "rco.merge-check/2"
CLEAN = "clean: no text conflict, no changed contract used"


@dataclass(frozen=True, slots=True)
class BranchHint:
    branch: str
    sha: str
    base: str
    overlap: tuple[str, ...]                          # files both sides changed
    impacted: tuple[tuple[str, tuple[str, ...]], ...]  # (file, names it references)
    changes: tuple[diff.Change, ...]                   # contract changes (no doc-only)
    conflicts: tuple[str, ...] = ()                    # files git merge-tree leaves conflicted

    @property
    def clean(self) -> bool:
        return not self.conflicts and not self.impacted

    @property
    def uses_changes(self) -> bool:
        """The branch's changed files use a contract the other side changed."""
        return bool(self.impacted)

    def to_obj(self) -> dict:
        return {
            "branch": self.branch, "sha": self.sha, "base": self.base, "clean": self.clean,
            "overlap": list(self.overlap), "conflicts": list(self.conflicts),
            "impacted": [{"file": f, "names": list(n)} for f, n in self.impacted],
            "changes": [{"op": c.op, "key": c.key, "kind": c.kind, "path": c.path,
                         "before": c.before, "after": c.after} for c in self.changes],
        }

    def brief(self, upstream: str) -> list[str]:
        if self.clean:
            return [f"- {CLEAN}"]
        out = ["### STRUCTURAL UPDATE REQUIRED", f"contracts changed on {upstream}."]
        if self.changes:
            out += ["", "#### contract changes (upstream):"]
            for c in self.changes:
                sign = {"added": "+ ADDED", "removed": "- REMOVED"}.get(c.op, "~ CHANGED")
                after = c.after or c.before
                out.append(f"{sign}: `{diff._qn(c)}` `{diff._human(after)}` ({c.path})")
        if self.conflicts:
            out += ["", "#### text conflicts (git merge-tree):"]
            out += [f"- `{p}`" for p in self.conflicts]
        if self.overlap:
            out += ["", "#### files changed on both sides:"]
            out += [f"- `{p}`" for p in self.overlap]
        if self.impacted:
            out += ["", "#### impacted files in your branch:"]
            out += [f"- `{f}` (calls {', '.join(f'`{n}`' for n in names)})"
                    for f, names in self.impacted]
        out += ["", "#### task:", "update the impacted files to the new contracts.",
                "do not re-read or modify unaffected modules."]
        return out


@dataclass(frozen=True, slots=True)
class TriageReport:
    schema: str
    target: str
    branches: tuple[BranchHint, ...]

    def to_obj(self) -> dict:
        return {"schema": self.schema, "target": self.target,
                "branches": [b.to_obj() for b in self.branches]}

    def to_markdown(self) -> str:
        title = "rco merge-check" if self.schema == SCHEMA_TRIAGE else "rco merge-check uses"
        lines = [f"# {title}  (target={self.target[:12]}, hint only: nothing is rebased or pushed)"]
        for b in self.branches:
            lines += ["", f"## {b.branch} ({b.sha[:12]})", *b.brief(self.target[:12])]
        return "\n".join(lines) + "\n"

    def exit_code(self) -> Exit:
        if self.schema == SCHEMA_NOTICE:
            return Exit.OK
        return Exit.OK if all(b.clean for b in self.branches) else Exit.FINDINGS


def _changed(repo: Path, a: str, b: str) -> tuple[list[str], tuple[gitread.Entry, ...]]:
    eb = gitread.ls_tree(repo, b)
    return diff.changed_paths(gitread.ls_tree(repo, a), eb), eb


def _name(c: diff.Change) -> str:
    return diff._qn(c).rsplit(".", 1)[-1]


_PY = frozenset(k.value for k in diff._PY_KINDS)


def _hint(repo: Path, branch: str, base: str, upstream: tuple[diff.Change, ...],
          upstream_paths: set[str], conflicts: tuple[str, ...] = ()) -> BranchHint:
    sha = gitread.resolve(repo, branch)
    mine, entries = _changed(repo, base, sha)
    contract = tuple(c for c in upstream if c.op != "doc")
    want = {refs.Target(c.path, c.key.split(":", 2)[2]): _name(c)
            for c in contract if c.kind in _PY}
    by_file: dict[str, set[str]] = {}
    if want and mine:
        sources = diff.code_sources(repo, entries)
        defs_map = build.build_map(repo, sha, sorted({t.path for t in want}))
        found = refs.references(set(want), defs_map, sources, in_files=mine)
        for t, locs in found.items():
            for loc in locs:
                by_file.setdefault(loc.rsplit(":", 1)[0], set()).add(want[t])
    impacted = tuple((f, tuple(sorted(ns))) for f, ns in sorted(by_file.items()))
    overlap = tuple(sorted(set(mine) & upstream_paths))
    return BranchHint(branch, sha, base, overlap, impacted, contract, conflicts)


def _need(branches: Sequence[str], cmd: str) -> None:
    if not branches:
        raise UsageError(f"{cmd} needs at least one BRANCH")


def triage(repo: Path, branches: Sequence[str], onto: str | None = None,
           progress: str = "rco merge-check") -> TriageReport:
    _need(branches, "merge-check")
    target = gitread.resolve(repo, onto or gitread.default_branch(repo, gitread.ONTO_HINT))
    hints = []
    for br in branches:
        sha = gitread.resolve(repo, br)
        base = gitread.merge_base(repo, target, sha)
        up = diff.diff(repo, base, target, progress=progress)
        up_paths, _ = _changed(repo, base, target)
        hints.append(_hint(repo, br, base, up.changes, set(up_paths),
                           gitread.merge_conflicts(repo, target, sha)))
    return TriageReport(SCHEMA_TRIAGE, target, tuple(hints))


@dataclass(frozen=True, slots=True)
class NoticeReport:
    """This PR's contract changes once, then per-branch impacts. Always exit 0."""

    schema: str
    head: str
    base: str
    changes: tuple[diff.Change, ...]
    branches: tuple[BranchHint, ...]

    def to_obj(self) -> dict:
        return {
            "schema": self.schema, "head": self.head, "base": self.base,
            "changes": [{"op": c.op, "key": c.key, "kind": c.kind, "path": c.path,
                         "before": c.before, "after": c.after} for c in self.changes],
            "branches": [
                {"branch": b.branch, "sha": b.sha, "base": b.base, "uses_changes": b.uses_changes,
                 "overlap": list(b.overlap),
                 "impacted": [{"file": f, "names": list(n)} for f, n in b.impacted]}
                for b in self.branches
            ],
        }

    def to_markdown(self) -> str:
        lines = [
            f"# rco merge-check uses  (this PR={self.head[:12]}, base={self.base[:12]}, "
            "hint only: nothing is rebased or pushed)",
            "",
            "## Contract changes in this PR",
        ]
        if self.changes:
            for c in self.changes:
                sign = {"added": "+ ADDED", "removed": "- REMOVED"}.get(c.op, "~ CHANGED")
                after = c.after or c.before
                lines.append(f"{sign}: `{diff._qn(c)}` `{diff._human(after)}` ({c.path})")
        else:
            lines.append("none")
        for b in self.branches:
            lines += ["", f"## {b.branch} ({b.sha[:12]})"]
            if not b.uses_changes and not b.overlap:
                lines.append(
                    "no files this branch changed use a contract this PR changed, "
                    "and no files changed on both sides"
                )
                continue
            if b.overlap:
                lines += ["", "files changed on both sides:"] + [f"- `{p}`" for p in b.overlap]
            if b.impacted:
                lines += ["", "files this branch changed that use a contract this PR changed:"]
                lines += [f"- `{f}` (calls {', '.join(f'`{n}`' for n in names)})"
                          for f, names in b.impacted]
        return "\n".join(lines) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def notice(repo: Path, base: str | None, head: str | None, others: Sequence[str],
            progress: str = "rco merge-check") -> NoticeReport:
    _need(others, "merge-check")
    mine = diff.diff(repo, base, head, progress=progress)
    head_sha = gitread.resolve(repo, mine.head)
    paths, _ = _changed(repo, mine.base, head_sha)
    contract = tuple(c for c in mine.changes if c.op != "doc")
    hints = []
    for br in others:
        b = gitread.merge_base(repo, head_sha, gitread.resolve(repo, br))
        hint = _hint(repo, br, b, mine.changes, set(paths))
        hints.append(hint)
    return NoticeReport(SCHEMA_NOTICE, head_sha, mine.base, contract, tuple(hints))


@dataclass(frozen=True, slots=True)
class MergeCheckReport:
    """Default `rco merge-check`: triage onto the target plus notice of this PR."""

    onto: TriageReport
    uses: NoticeReport

    # compact on purpose (card 1407): conflicted files and uses, never the
    # contract change lists, which `rco diff` prints when an agent needs them
    def to_obj(self) -> dict:
        t, n = self.onto, self.uses
        return {
            "schema": SCHEMA_MERGE_CHECK,
            "onto": {"schema": t.schema, "target": t.target, "branches": [
                {"branch": b.branch, "sha": b.sha, "base": b.base, "clean": b.clean,
                 "conflicts": list(b.conflicts),
                 "impacted": [{"file": f, "names": list(ns)} for f, ns in b.impacted]}
                for b in t.branches]},
            # one verdict per branch, onto.clean; this part says only whether the
            # branch uses this PR's changes, so it cannot read as a second verdict
            "uses": {"schema": n.schema, "head": n.head, "base": n.base,
                     "changes": len(n.changes), "branches": [
                {"branch": b.branch, "sha": b.sha, "uses_changes": b.uses_changes,
                 "overlap": list(b.overlap),
                 "impacted": [{"file": f, "names": list(ns)} for f, ns in b.impacted]}
                for b in n.branches]},
        }

    def to_markdown(self) -> str:
        t, n = self.onto, self.uses
        out = [f"# rco merge-check  (onto={t.target[:12]}, this PR={n.head[:12]}, "
               "hint only: nothing is rebased or pushed)", "", "## Text conflicts onto the target"]
        for b in t.branches:
            out += ["", f"### {b.branch} ({b.sha[:12]})"]
            if b.clean:
                out.append(f"- {CLEAN}")
            out += [f"- conflict: `{p}`" for p in b.conflicts]
            out += [f"- `{f}` calls changed {', '.join(f'`{x}`' for x in ns)}"
                    for f, ns in b.impacted]
        out += ["", f"## uses of this PR's changes ({len(n.changes)} contract changes; "
                "`rco diff` lists them)"]
        for b in n.branches:
            out += ["", f"### {b.branch} ({b.sha[:12]})"]
            if not b.uses_changes and not b.overlap:
                out.append("- none")
            out += [f"- changed on both: `{p}`" for p in b.overlap]
            out += [f"- `{f}` calls {', '.join(f'`{x}`' for x in ns)}" for f, ns in b.impacted]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return self.onto.exit_code()


def merge_check(repo: Path, branches: Sequence[str], onto: str | None = None,
                base: str | None = None, head: str | None = None,
                progress: str = "rco merge-check") -> MergeCheckReport:
    _need(branches, "merge-check")
    if base is None and onto is not None:  # --onto names the target: no default branch (card 1542)
        base = gitread.merge_base(repo, gitread.resolve(repo, onto),
                                  gitread.resolve(repo, head or "HEAD"))
    rep = MergeCheckReport(
        triage(repo, branches, onto, progress=progress),
        notice(repo, base, head, branches, progress=progress),
    )
    from rco.core.record import note_merge_check, overlap_paths
    note_merge_check(overlap_paths(*(b.overlap for b in rep.onto.branches),
                                   *(b.overlap for b in rep.uses.branches)))
    return rep
