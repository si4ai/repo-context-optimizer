from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from .ranges import Slice, slice_texts

SLICE_MODES = ("files", "symbols")


def head_texts(repo, sha: str, paths: Iterable[str]) -> dict[str, str]:
    """path -> text of the given paths at sha, read through gitread (once per blob per run)."""
    from rco.ci.suspects import readable, text_of
    from rco.core import gitread
    from rco.core.sources import Sources
    want = set(paths)
    ents = [e for e in readable(gitread.ls_tree(repo, sha)) if e.path in want]
    src = Sources(repo, ents)
    src.fetch([e.path for e in ents])
    out = {}
    for e in ents:
        t = text_of(src[e.path])
        if t is not None:
            out[e.path] = t
    return out


class SliceReport:
    """A suspects report plus its slice: the report's own JSON keys and markdown, unchanged,
    then slice_mode, slice_ranges and slice (JSON) or a "## slice" section (markdown)."""

    def __init__(self, report, sl: Slice) -> None:
        self.report = report
        self.slice = sl

    def to_obj(self) -> dict:
        obj = self.report.to_obj()
        obj["slice_mode"] = self.slice.mode
        obj["slice_ranges"] = [{"path": p, "start": s, "end": e} for p, s, e in self.slice.ranges]
        obj["slice"] = self.slice.text
        return obj

    def to_markdown(self) -> str:
        md = self.report.to_markdown().rstrip("\n") + "\n"
        if not self.slice.ranges:
            return md + f"\n## slice ({self.slice.mode})\n\nno flagged file to slice\n"
        return md + f"\n## slice ({self.slice.mode})\n\n```\n{self.slice.text}```\n"

    def exit_code(self):
        return self.report.exit_code()


def with_slice(repo, report, mode: str) -> SliceReport:
    """The report with the slice of its listed findings' files, read at the report's head."""
    hits: dict[str, list[int]] = {}
    for f in report.findings:
        hits.setdefault(f.path, []).append(f.line)
    texts = head_texts(repo, report.head, hits) if hits and report.head else {}
    return SliceReport(report, slice_texts(texts, {p: h for p, h in hits.items() if p in texts}, mode))
