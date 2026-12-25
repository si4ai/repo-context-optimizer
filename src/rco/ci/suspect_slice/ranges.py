from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from .symbols import Sym, symbols_of, header_end

@dataclass(slots=True)
class Span:
    start: int
    end: int
    hop: bool = False    # only a 1-hop neighbour put it here
    hits: list[int] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Slice:
    mode: str
    ranges: tuple[tuple[str, int, int], ...]
    text: str

    @property
    def lines(self) -> int:
        return sum(e - s + 1 for _, s, e in self.ranges)


SMALL_FILE = 80


WINDOW = 20


MAX_FILE_LINES = 400


MAX_TOTAL_LINES = 4000


def merge(ranges: Iterable[Span]) -> list[Span]:
    out: list[Span] = []
    for r in sorted(ranges, key=lambda r: (r.start, r.end)):
        if out and r.start <= out[-1].end + 1:
            last = out[-1]
            last.end = max(last.end, r.end)
            last.hop = last.hop and r.hop
            last.hits = sorted(set(last.hits) | set(r.hits))
        else:
            out.append(Span(r.start, r.end, r.hop, list(r.hits)))
    return out


def _size(ranges: Sequence[Span]) -> int:
    return sum(r.end - r.start + 1 for r in ranges)


def _window(line: int, n: int, width: int = WINDOW) -> Span:
    return Span(max(1, line - width), min(n, line + width), False, [line])


def file_ranges(path: str, text: str, hits: Iterable[int], hops: bool = True) -> list[Span]:
    """merged 1-based line ranges of one file's symbol-level slice for its finding lines."""
    lines = text.split("\n")
    n = len(lines) - 1 if lines and lines[-1] == "" else len(lines)
    n = max(n, 1)
    hits = sorted({min(max(1, h), n) for h in hits})
    if n <= SMALL_FILE or not hits:
        return [Span(1, n, False, hits)]
    symbols = symbols_of(path, text)
    ranges: list[Span] = []
    chosen: list[Sym] = []
    for h in hits:
        holder = None
        if symbols:
            inside = [s for s in symbols if s.start <= h <= s.end and s.kind != "class"]
            if not inside:
                inside = [s for s in symbols if s.start <= h <= s.end]
            holder = max(inside, key=lambda s: (s.start, -s.end), default=None)
        if holder is None:
            ranges.append(_window(h, n))
        else:
            ranges.append(Span(holder.start, holder.end, False, [h]))
            chosen.append(holder)
    if symbols and hops and chosen:
        names = {s.name for s in chosen if s.name}
        called = set().union(*(s.calls for s in chosen))
        picked = {(s.start, s.end) for s in chosen}
        for s in symbols:
            if not s.name or (s.start, s.end) in picked or s.kind == "class":
                continue
            if s.name in called or (s.calls & names):
                ranges.append(Span(s.start, s.end, True))
                picked.add((s.start, s.end))
    if symbols:
        he = header_end(path, text, symbols)
        if he:
            ranges.append(Span(1, he))
    ranges = merge(ranges)
    return _cap_file(ranges, n)


def _cap_file(ranges: list[Span], n: int) -> list[Span]:
    if _size(ranges) <= MAX_FILE_LINES:
        return ranges
    ranges = merge([r for r in ranges if not r.hop])
    if _size(ranges) <= MAX_FILE_LINES:
        return ranges
    out: list[Span] = []
    for r in ranges:
        if r.end - r.start + 1 > MAX_FILE_LINES // 2 and r.hits:
            out += [Span(max(r.start, h - WINDOW), min(r.end, h + WINDOW), False, [h]) for h in r.hits]
        elif r.end - r.start + 1 > MAX_FILE_LINES // 2:
            continue  # a long header or neighbour with no finding
        else:
            out.append(r)
    return merge(out)


def slice_texts(texts: Mapping[str, str], hits: Mapping[str, Sequence[int]], mode: str = "symbols",
                hops: bool = True, max_total: int = MAX_TOTAL_LINES) -> Slice:
    """The slice of the files in hits (path -> finding lines), reading texts (path -> text) only.

    mode "files" sends each flagged file whole (today's file-level slice); "symbols" cuts
    each file to the symbols and windows around its findings."""
    if mode not in ("files", "symbols"):
        raise ValueError(f"slice mode is files or symbols, not {mode!r}")
    per: dict[str, list[Span]] = {}
    lines_of: dict[str, list[str]] = {}
    for path in sorted(hits):
        text = texts.get(path)
        if text is None:
            continue
        lines_of[path] = text.split("\n")
        n = len(lines_of[path]) - 1 if len(lines_of[path]) > 1 and lines_of[path][-1] == "" else len(lines_of[path])
        if mode == "files":
            per[path] = [Span(1, max(n, 1), False, sorted(hits[path]))]
        else:
            per[path] = file_ranges(path, text, hits[path], hops)
    total = sum(_size(r) for r in per.values())
    if mode == "symbols" and total > max_total:
        for path in per:
            per[path] = merge([r for r in per[path] if not r.hop])
        total = sum(_size(r) for r in per.values())
    if mode == "symbols" and total > max_total:
        for path in per:
            out = []
            for r in per[path]:
                if r.hits and r.end - r.start + 1 > 2 * WINDOW + 1:
                    out += [Span(max(r.start, h - WINDOW // 2), min(r.end, h + WINDOW // 2), False, [h])
                            for h in r.hits]
                else:
                    out.append(r)
            per[path] = merge(out)
    ranges = tuple((p, r.start, r.end) for p in sorted(per) for r in per[p])
    blocks = []
    for p, s, e in ranges:
        body = "\n".join(lines_of[p][s - 1:e])
        blocks.append(f"=== {p}:{s}-{e}\n{body}")
    return Slice(mode, ranges, "\n".join(blocks) + ("\n" if blocks else ""))
