"""The measured record line `rco map`, `rco tests` and `rco merge-check` print on stderr.

Each command prints its own segment, always, including when `.rco/` exists.
`note()` prefixes `rco: `, so the line is pasteable as
`rco: map 4.1k tok vs 38k (12 files)`, `rco: tests 14/212`,
`rco: tests run_all 212/212 (reason)` or `rco: merge-check 0 overlaps`.

map compares estimated tokens of `parts` (the outlined --for nodes an
agent looks up) against the tokens of the `--for` files themselves, not
whole-JSON `used`. tests prints selected/total test files at HEAD. On
run_all it prints the suite size and the first reason, not the graph
selection labelled as tests. merge-check prints the number of distinct
paths in the report's overlap lists.
"""
from __future__ import annotations

from pathlib import Path
from typing import Sequence, cast

from rco.core import textio
from rco.core.canon import canonical_json
from rco.core.forest_model import Pack, estimate_tokens, pack_to_obj
from rco.core.output import counted, note


def fmt_tokens(n: int) -> str:
    """Compact token count: `999`, `4.1k`, `38k` (no trailing `.0`)."""
    if n < 1000:
        return str(n)
    s = f"{n / 1000:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return s + "k"


def map_segment(parts_tokens: int, file_tokens: int, n_files: int) -> str:
    return f"map {fmt_tokens(parts_tokens)} tok vs {fmt_tokens(file_tokens)} ({n_files} files)"


def tests_segment(selected: int, total: int, run_all: bool = False,
                  reason: str | None = None) -> str:
    if run_all:
        line = f"tests run_all {total}/{total}"
        if reason:
            line += f" ({_one_line(reason)})"
        return line
    return f"tests {selected}/{total}"


def merge_check_segment(overlaps: int) -> str:
    return f"merge-check {counted(overlaps, 'overlap')}"


def emit_record(segment: str) -> None:
    """One stderr line: `rco: <segment>`."""
    note(segment)


def parts_tokens(pack: Pack) -> int:
    """Tokens of the map's `parts` array, as in the JSON the command emits.

    An empty `parts` list is 0: there is nothing for an agent to look up.
    """
    parts = pack_to_obj(pack)["parts"]
    if not parts:
        return 0
    return estimate_tokens(textio.decode_outside(canonical_json(parts)))


def file_tokens(repo: Path, sha: str, for_paths: Sequence[str] | None) -> tuple[int, int]:
    """`(tokens, file_count)` of the `--for` files at sha; 0, 0 when there are none."""
    from rco.core import gitread, modules
    if not for_paths or not gitread.has_commit(repo, sha):
        return 0, 0
    fps = sorted({modules.for_path(p) for p in for_paths})
    ents = {e.path: e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)}
    have = [p for p in fps if p in ents]
    if not have:
        return 0, 0
    from rco.core.reader import GitSource
    from rco.core.views import TokenReader
    reader = TokenReader(GitSource(repo))
    blobs = {p: ents[p].blob for p in have}
    data: dict[str, bytes] = {}

    def prefetch(miss: list[str]) -> None:  # the blobs the cache lacks, in one git call
        data.update(reader.read([blobs[p] for p in miss]))

    def count(p: str) -> int:
        blob = blobs[p]
        if blob not in data:
            data.update(reader.read([blob]))
        return estimate_tokens(textio.decode_outside(data[blob]))

    # kept by blob id (card 1582): a file counted before is not read again.
    # one batch for every file, not one cached() per file (card 1601)
    got = reader.views("file_tokens", {p: [blobs[p]] for p in have}, count,
                       code=("rco.core.forest_model",), prefetch=prefetch)
    return sum(cast("int", got[p]) for p in have), len(have)


def note_map(pack: Pack, repo: Path, for_paths: Sequence[str] | None) -> str:
    """Print the map record line; return the segment (for tests)."""
    pt = parts_tokens(pack)
    ft, n = file_tokens(repo, pack.sha, for_paths)
    seg = map_segment(pt, ft, n)
    emit_record(seg)
    return seg


def note_tests(selected: int, total: int, run_all: bool = False,
               reason: str | None = None) -> str:
    seg = tests_segment(selected, total, run_all, reason)
    emit_record(seg)
    return seg


def note_merge_check(overlaps: int) -> str:
    seg = merge_check_segment(overlaps)
    emit_record(seg)
    return seg


def overlap_paths(*groups: Sequence[str]) -> int:
    """Distinct paths across overlap lists. An empty list is 0, not a finding."""
    found: set[str] = set()
    for g in groups:
        found.update(g)
    return len(found)


def _one_line(text: str) -> str:
    return " ".join(text.split())
