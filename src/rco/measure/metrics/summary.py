"""Roll-up summarization across multiple rco-metrics.json files."""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from rco.core.output import Exit, UsageError, note
from rco.measure.metrics.pr import METRICS_NAME
from rco.measure.metrics.validate import load_file

SCHEMA_SUMMARY = "rco.metrics.summary/1"


def _collect(paths: Sequence[Path]) -> tuple[list[tuple[Path, dict]], int]:
    """Load documents from files and directories; skip bad files only in dirs."""
    found: list[tuple[Path, dict]] = []
    skipped = 0
    if not paths:
        raise UsageError("metrics summary needs a file or directory")
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            found.append((p, load_file(p)))
            continue
        if not p.is_dir():
            raise UsageError(f"not a file or directory: {p}")
        matches = sorted(q for q in p.rglob(METRICS_NAME) if q.is_file())
        for q in matches:
            try:
                found.append((q, load_file(q)))
            except UsageError as e:
                note(str(e))
                skipped += 1
    return found, skipped


def _key(doc: dict) -> tuple[object, object]:
    return (doc.get("pr"), doc.get("head_sha"))


def _ratio(doc: dict) -> float | None:
    r = doc.get("ratio_tokens")
    return r if isinstance(r, (int, float)) else None


def _saved(doc: dict, field: str) -> int:
    return int(doc["without_rco"][field]) - int(doc["with_rco"][field])


def _pr_ref(doc: dict, path: Path) -> dict:
    out = {"path": path.as_posix(), "ratio_tokens": _ratio(doc),
           "head_sha": doc.get("head_sha"), "pr": doc.get("pr")}
    return out


def summarize(paths: Sequence[Path]) -> "SummaryReport":
    """A roll-up of many rco-metrics.json files into one trend."""
    found, skipped = _collect(paths)
    unique: dict[tuple[object, object], tuple[Path, dict]] = {}
    for path, doc in found:
        k = _key(doc)
        if k in unique:
            skipped += 1
            continue
        unique[k] = (path, doc)
    rows = list(unique.values())
    ratios = [_ratio(d) for _, d in rows if _ratio(d) is not None]
    mean = round(sum(ratios) / len(ratios), 4) if ratios else None
    median = round(float(statistics.median(ratios)), 4) if ratios else None
    bytes_saved = sum(_saved(d, "bytes") for _, d in rows)
    tokens_saved = sum(_saved(d, "tokens") for _, d in rows)
    ranked = [( _ratio(d), path, d) for path, d in rows if _ratio(d) is not None]
    best = worst = None
    if ranked:
        # lower ratio is more savings (best); ties: lower pr, then head_sha
        def sort_key(item: tuple[float, Path, dict]) -> tuple:
            r, path, d = item
            pr = d.get("pr")
            prn = pr if isinstance(pr, int) else 0
            return (r, prn, str(d.get("head_sha") or ""), path.as_posix())
        ordered = sorted(ranked, key=sort_key)
        best = _pr_ref(ordered[0][2], ordered[0][1])
        worst = _pr_ref(ordered[-1][2], ordered[-1][1])
    if not rows:
        raise UsageError("no usable rco-metrics.json files")
    return SummaryReport(
        count=len(rows),
        mean_ratio=mean,
        median_ratio=median,
        bytes_saved=bytes_saved,
        tokens_saved=tokens_saved,
        best=best,
        worst=worst,
        skipped=skipped,
    )


def _fmt_ratio(r: float | None) -> str:
    return "n/a" if r is None else f"{r:.4f}"


def _fmt_pr(item: dict | None, label: str) -> str:
    if item is None:
        return f"{label}: n/a"
    pr = item.get("pr")
    who = f"PR {pr}" if pr is not None else (item.get("head_sha") or item.get("path"))
    return f"{label}: {who} (ratio {_fmt_ratio(item.get('ratio_tokens'))})"


@dataclass(frozen=True)
class SummaryReport:
    count: int
    mean_ratio: float | None
    median_ratio: float | None
    bytes_saved: int
    tokens_saved: int
    best: dict | None
    worst: dict | None
    skipped: int

    def to_obj(self) -> dict:
        return {
            "schema": SCHEMA_SUMMARY,
            "count": self.count,
            "mean_ratio": self.mean_ratio,
            "median_ratio": self.median_ratio,
            "bytes_saved": self.bytes_saved,
            "tokens_saved": self.tokens_saved,
            "best": self.best,
            "worst": self.worst,
            "skipped": self.skipped,
        }

    def to_markdown(self) -> str:
        lines = [
            "# rco metrics summary",
            "",
            f"- count: {self.count}",
            f"- mean ratio: {_fmt_ratio(self.mean_ratio)}",
            f"- median ratio: {_fmt_ratio(self.median_ratio)}",
            f"- bytes saved: {self.bytes_saved}",
            f"- tokens saved: {self.tokens_saved}",
            f"- {_fmt_pr(self.best, 'best')}",
            f"- {_fmt_pr(self.worst, 'worst')}",
        ]
        if self.skipped:
            lines.append(f"- skipped: {self.skipped}")
        return "\n".join(lines) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK

