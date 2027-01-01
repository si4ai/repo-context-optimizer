"""Repository and diff scanning, readers, and finding assembly for rco suspects."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Iterable

from rco.ci import suspect_behavior as B, suspect_rules as R, suspect_structure as S
from rco.ci.suspects.deps import dep_hits
from rco.ci.suspects.report import (
    Finding,
    Hit,
    MAX_BYTES,
    SuspectsReport,
    _code_marks,
    _snippet,
)
from rco.ci.suspects.scanner import (
    _behavior_hits_with_caps,
    _own_name_hit,
    _scan_text_with_caps,
    archive_name_hits,
    combos,
    scan_text,
    structure_hits,
    text_hits,
)
from rco.core import diff as core_diff, gitread, textio
from rco.core.output import UsageError, counted
from rco.core.reader import BaseReader


def _demote(conf: str) -> str:
    return {"high": "medium", "medium": "low"}.get(conf, conf)


def findings_of(path: str, hits: Iterable[Hit]) -> list[Finding]:
    """Findings for one file: tag hits dropped, a test file one step lower, one per (line, sign)."""
    tested = bool(R.TESTY_PATH.search(path))
    best: dict[tuple[int, int], Finding] = {}
    for h in hits:
        if h.conf == R.TAG:
            continue
        conf = _demote(h.conf) if tested and not h.keep else h.conf
        f = Finding(path, h.line, h.sign, h.rule, conf, h.why, h.text)
        key = (h.line, h.sign)
        old = best.get(key)
        if old is None or R.CONF_ORDER[conf] > R.CONF_ORDER[old.confidence]:
            best[key] = f
    return sorted(best.values(), key=lambda f: (f.line, f.sign, f.rule))


def _glob_re(glob: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def matches(path: str, globs: Iterable[re.Pattern[str]]) -> bool:
    return any(g.match(path) for g in globs)


def readable(entries: Iterable[gitread.Entry]) -> list[gitread.Entry]:
    return [e for e in entries if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]


def text_of(data: bytes | None) -> str | None:
    """The file as text, or None for a binary, a missing or an oversized file."""
    if data is None or len(data) > MAX_BYTES or b"\0" in data[:8192] or data.startswith(gitread.LFS_MAGIC):
        return None
    return textio.decode_outside(data)


# ------------------------------------------------------------------ entry points


def suspects(repo: Path, revs: list[str], diff: bool, snapshot: str | None, ignore: list[str],
             scope: list[str], min_confidence: str, strict: bool, slice_mode: str | None = None,
             classifier_mode: str | None = None, shadow_log: str | None = None):
    """The report for one tree (`rco suspects [REV]`) or one change (`--diff [BASE [HEAD]]`)."""
    t0 = time.perf_counter()
    if min_confidence not in R.CONF_ORDER:
        raise UsageError(f"--min-confidence is low, medium or high, not {min_confidence!r}")
    if scope and not diff:
        raise UsageError("--scope needs --diff")
    skip = [_glob_re(g) for g in ignore]
    if diff:
        from rco.ci import suspect_diff
        if len(revs) > 2:
            raise UsageError("suspects --diff takes at most BASE and HEAD")
        base, head = core_diff.resolve_range(repo, revs[0] if revs else None,
                                             revs[1] if len(revs) > 1 else None, snapshot)
        found, scanned, skipped = suspect_diff.scan_change(repo, base, head, skip, [_glob_re(g) for g in scope])
        mode = "diff"
    else:
        if len(revs) > 1:
            raise UsageError("suspects takes one REV; use --diff for two")
        base = ""
        head = gitread.snapshot(repo, snapshot) if snapshot else (
            gitread.resolve(repo, revs[0]) if revs else _head(repo))
        found, scanned, skipped = scan_tree(repo, head, skip)
        mode = "tree"
    shown = tuple(sorted((f for f in found if R.CONF_ORDER[f.confidence] >= R.CONF_ORDER[min_confidence]),
                         key=lambda f: (f.path, f.line, f.sign, f.rule)))
    rep = SuspectsReport(mode, base, head, min_confidence, scanned, skipped, shown,
                         len(found) - len(shown), strict, time.perf_counter() - t0)
    textio.Output.stderr(f"rco suspects: {counted(scanned, 'file')} read, {counted(len(shown), 'finding')} ({rep.hidden} lower) in {rep.seconds:.3f}s")
    from rco.models.rco_suspects import shadow as suspect_shadow
    try:
        resolved_mode = suspect_shadow.resolve_mode(classifier_mode)
    except ValueError as e:
        raise UsageError(str(e)) from e
    if shadow_log and resolved_mode != "shadow":
        raise UsageError("--shadow-log needs --classifier-mode shadow")
    if resolved_mode == "shadow":
        suspect_shadow.record_shadow(repo, rep, ignore, shadow_log)
    if slice_mode is None:
        return rep
    from rco.ci import suspect_slice
    if slice_mode not in suspect_slice.SLICE_MODES:
        raise UsageError(f"--slice-mode is files or symbols, not {slice_mode!r}")
    return suspect_slice.with_slice(repo, rep, slice_mode)


def _head(repo: Path) -> str:
    if not gitread.has_commit(repo, "HEAD"):
        raise UsageError("no commits yet: nothing to scan")
    return gitread.resolve(repo, "HEAD")


class SuspectReader(BaseReader):
    """The tree-mode findings of one file, kept by its path and blob id (card 1594 step 5).

    The value is {"scanned": whether the file is text, "found": its findings as lists}, the
    row scan_tree kept before; a file whose row is stored is not read."""

    name = "suspect_scan"
    code = ("rco.ci.suspects", "rco.ci.suspect_rules", "rco.ci.suspect_text", "rco.ci.suspect_structure",
            "rco.ci.suspect_behavior")

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]

    def build(self, path, data, **ctx):
        text = text_of(data)
        if text is None:
            return {"scanned": False, "found": [], "caps": {}}
        hits, caps = _scan_text_with_caps(path, text)
        found = findings_of(path, hits)
        return {"scanned": True,
                "found": [[f.line, f.sign, f.rule, f.confidence, f.why, f.text] for f in found],
                "caps": caps}


class SuspectDiffReader(BaseReader):
    """What suspects --diff needs of one side of one changed file (card 1594 step 5).

    The value holds whether the file is text, its diff-mode hits, and the lines that carry
    an authentication or CI gate check (not comments), which the removed-check rules count
    on the added lines. Kept by path and blob id, so a side stored before is not read."""

    name = "suspect_diff_scan"
    code = ("rco.ci.suspects", "rco.ci.suspect_diff", "rco.ci.suspect_rules", "rco.ci.suspect_text",
            "rco.ci.suspect_structure", "rco.ci.suspect_behavior")

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]

    def build(self, path, data, **ctx):
        from rco.ci.suspect_diff import _AUTH, _COMMENTISH, _GATE
        text = text_of(data)
        if text is None:
            return {"text": False, "hits": [], "auth": [], "gate": []}
        lines = text.split("\n")
        def marked(rx):
            return [n for n, t in enumerate(lines, 1) if rx.search(t) and not _COMMENTISH.match(t)]
        return {"text": True, "hits": [_hit_obj(h) for h in scan_text(path, text, diff=True)],
                "auth": marked(_AUTH), "gate": marked(_GATE)}


def _hit_obj(h: Hit) -> list:
    return [h.line, h.rule, h.sign, h.conf, h.why, h.text, sorted(h.tags), h.cap, h.keep, list(h.near)]


def hit_of(o: list) -> Hit:
    """The Hit a SuspectDiffReader row stored with _hit_obj."""
    line, rule, sign, conf, why, text, tags, cap, keep, near = o
    return Hit(line, rule, sign, conf, why, text, frozenset(tags), cap, keep, tuple(near))


def scan_tree(repo: Path, sha: str, skip: list[re.Pattern[str]]) -> tuple[list[Finding], int, int]:
    """Findings of every readable file at sha. Each file's findings are kept by its blob id,
    path and the scanner's code (card 1582): a file with a stored scan is not read."""
    from rco.core.sources import Sources
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return scan_tree(repo, sha, skip)
    ents = [e for e in readable(gitread.ls_tree(repo, sha)) if not matches(e.path, skip)]
    sources = Sources(repo, ents)
    done = sources.reader.like(SuspectReader).get(sources, [e.path for e in ents])
    out: list[Finding] = []
    scanned = skipped = 0
    for h, top in archive_name_hits([e.path for e in ents]):
        out.append(Finding(top + "/", 1, h.sign, h.rule, h.conf, h.why, top))
    for e in ents:
        d = done[e.path]
        if not d["scanned"]:
            skipped += 1
            if S.shipped_binary(e.path, False):
                out.append(Finding(e.path, 1, 11, "shipped-binary", "low",
                                   "an executable or library shipped in the tree, listed by name and not decoded",
                                   e.path.rsplit("/", 1)[-1]))
            continue
        scanned += 1
        out += [Finding(e.path, *f) for f in d["found"]]
    caps_by_path = {e.path: done[e.path].get("caps", {}) for e in ents if done[e.path]["scanned"]}
    skip_graph = lambda p: bool(R.TESTY_PATH.search(p) or R.DOC_PATH.search(p) or R.DATA_PATH.search(p))  # noqa: E731
    from rco.registry import lang_of
    if B.graph_can_fire(caps_by_path, skip_graph, lang_of):
        from rco.core.imports import file_graph
        edges = file_graph([e.path for e in ents], sources)
        out += [Finding(*f) for f in B.graph_findings(edges, caps_by_path, skip_graph)]
    return out, scanned, skipped

