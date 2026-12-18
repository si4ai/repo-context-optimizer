"""Token-efficiency metrics for one pull request, and a roll-up over many.

One file per pull request, rco-metrics.json, compares what an agent would
read without rco (every changed file at the head, plus the in-repo files
those import, one hop, plus the files that import a changed file whose
public signature changed) with what it reads with rco (the `rco map --for
CHANGED` JSON plus the changed files, the files the agent still opens).
A skipped map is a tie. Both sides are counted in bytes and in tokens of one
tokenizer. The with/without definition is shared with `rco replay` in
`rco.measure.meter.read_set` (cards 1351 and 1359). The file schema is an integer 1, the same document the-mill
already uploads, so a roll-up can mix sources.

    metrics.write_metrics(...) writes one rco-metrics.json file.
    metrics.summarize(paths) rolls many of those files up.
    metrics.check(doc) reports missing or wrong-typed fields on a
    rco.baseline/1 document.
"""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from rco import __version__
from rco.core import gitread, textio
from rco.core.reader import BaseReader
from rco.measure.meter import (arms, interface_changed, map_object, merge_graphs, map_is_skipped,
                               read_set)
from rco.core.imports import file_graph
from rco.core.output import Exit, UsageError, note

SCHEMA = 1
SCHEMA_SUMMARY = "rco.metrics.summary/1"
TOKENIZER = "tiktoken o200k_base"
FIELDS = ("schema", "pr", "base_sha", "head_sha", "rco_version", "tokenizer",
          "changed_files", "without_rco", "with_rco", "ratio_tokens")
SIDE_FIELDS = ("files", "bytes", "tokens")
METRICS_NAME = "rco-metrics.json"
def estimate(text: str) -> int:
    """rco's own estimate (characters / 4), the fallback count."""
    return len(text) // 4


def counter() -> tuple[str, Callable[[str], int]]:
    """The tokenizer the metrics use, and its name; rco's estimate if absent."""
    try:
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")
    except Exception as e:  # missing package or no encoding file
        note(f"tiktoken unavailable ({type(e).__name__}); using chars/4")
        return "estimate chars/4", estimate
    return TOKENIZER, lambda s: len(enc.encode(s, disallowed_special=()))


def _is_code(path: str) -> bool:
    from rco.registry import lang_of
    return bool(lang_of(path))


class ContractReader(BaseReader):
    """The public contract of one file, kept by its blob id (card 1594 step 5)."""

    name = "public_contract"
    code = ("rco.core.contract",)

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]  # the contract depends on the language of the path

    def build(self, path, data, **ctx):
        from rco.core.contract import public_contract
        return sorted([k, q, sig, [list(a) for a in attrs]] for k, q, sig, attrs in public_contract(path, data))


def _interface_paths(changed: Sequence[str], base_blobs: Mapping[str, bytes],
                     head_blobs: Mapping[str, bytes]) -> list[str]:
    return [p for p in changed
            if _is_code(p) and interface_changed(p, base_blobs.get(p), head_blobs.get(p))]


def measure(changed: Sequence[str], graph: Mapping[str, Sequence[str]],
            blobs: Mapping[str, bytes], map_text: str,
            count: Callable[[str], int],
            base_blobs: Mapping[str, bytes] | None = None,
            importer_graph: Mapping[str, Sequence[str]] | None = None,
            interface: Sequence[str] | None = None) -> dict:
    """Both sides of the comparison; files not in blobs (deleted) are skipped.

    `without` is the changed files, plus one import hop, plus importers of
    files whose public signature changed (card 1359). `with` is the `rco map`
    JSON text (map_text, counted as given; card 1388) plus the changed files
    (card 1351). A skipped map is a tie.
    """
    present = [p for p in changed if p in blobs]
    if interface is None:
        interface = (_interface_paths(changed, base_blobs, blobs)
                     if base_blobs is not None else [])
    _c, imported, importers = read_set(
        present, graph, interface,
        importer_graph if importer_graph is not None else graph)
    imported = [p for p in imported if p in blobs]
    importers = [p for p in importers if p in blobs]
    reads = present + imported + importers

    def text(paths: list[str]) -> str:
        return "".join(textio.decode_outside(blobs[p]) for p in paths)

    skipped = map_is_skipped(map_object(map_text))
    map_tokens = 0 if skipped else count(map_text)
    importer_tokens = count(text(importers))
    without, with_ = arms(
        changed_tokens=count(text(present)),
        imported_tokens=count(text(imported)),
        map_tokens=map_tokens,
        skipped=skipped,
        n_changed=len(present),
        n_imported=len(imported),
        importer_tokens=importer_tokens,
        n_importers=len(importers),
    )
    without_bytes = sum(len(blobs[p]) for p in reads)
    with_bytes = (without_bytes if skipped
                  else len(textio.key_bytes(map_text)) + sum(len(blobs[p]) for p in present))
    without = {**without, "bytes": without_bytes,
               "importer_files": len(importers), "importer_tokens": importer_tokens}
    with_ = {**with_, "bytes": with_bytes}
    ratio = (round(with_["tokens"] / without["tokens"], 4)
             if without["tokens"] else None)
    return {"changed_files": len(present), "without_rco": without, "with_rco": with_,
            "ratio_tokens": ratio}


def _regular(entries: Sequence[gitread.Entry]) -> dict[str, str]:
    """path -> blob id of every regular file (not a symlink or submodule)."""
    return {e.path: e.blob for e in entries
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)}


def write_metrics(repo: Path, base: str, head: str, pr: int, map_text: str,
                  count: Callable[[str], int], tokenizer: str) -> dict:
    """Build the schema-1 document for one pull request at two resolved SHAs."""
    base_sha = gitread.resolve(repo, base)
    head_sha = gitread.resolve(repo, head)
    tree = _regular(gitread.ls_tree(repo, head_sha))
    from rco.core.diff import changed_paths
    changed = changed_paths(gitread.ls_tree(repo, base_sha),
                            gitread.ls_tree(repo, head_sha))
    from rco.core.reader import BaseReader, GitSource
    from rco.core.sources import Sources

    def _sources(sha: str) -> Sources:
        ents = [e for e in gitread.ls_tree(repo, sha)
                if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]
        return Sources(repo, ents, reader=BaseReader(GitSource(repo)))

    def _code_and_graph(sources: Sources) -> tuple[Sources, dict]:
        code = sources.subset(_is_code)
        return code, file_graph(sorted(sources), code)

    head_src, base_src = _sources(head_sha), _sources(base_sha)
    code, graph = _code_and_graph(head_src)
    base_code, base_graph = _code_and_graph(base_src)
    present = [p for p in changed if p in tree]
    contracts = ContractReader(head_src.reader.source, head_src.reader.cache)
    sides = [q for q in changed if _is_code(q)]
    head_c = contracts.get(head_src, [q for q in sides if q in head_src])
    base_c = contracts.get(base_src, [q for q in sides if q in base_src])
    interface = [q for q in sides if base_c.get(q, []) != head_c.get(q, [])]
    _c, imported, importers = read_set(present, graph, interface,
                                       merge_graphs(graph, base_graph))
    want = [q for q in present + imported + importers if q in tree]
    # the counted files' bytes are counted and tokenized as they are, so they are read
    # through Sources (the reader's lazy bytes): raw text is never stored (card 1594 step 5)
    head_src.fetch(want)
    blobs = {q: head_src[q] for q in want}
    doc = {
        "schema": SCHEMA,
        "pr": pr,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "rco_version": __version__,
        "tokenizer": tokenizer,
        **measure(changed, graph, blobs, map_text, count,
                  importer_graph=merge_graphs(graph, base_graph), interface=interface),
    }
    return doc


def check(doc: object) -> list[str]:
    """A list of missing or wrong-typed fields; empty when the file is usable.

    `check` accepts only `rco.baseline/1` (card 1396). There is no
    schema-1 compatibility path. The `metrics check` command is gone (card 1399).
    """
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    if doc.get("schema") != "rco.baseline/1":
        if "schema" not in doc:
            return ["missing schema"]
        return [f"schema {doc.get('schema')!r} != 'rco.baseline/1'"]
    return _check_baseline(doc)


def _check_baseline(doc: dict) -> list[str]:
    need = ("schema", "rco_version", "method", "tokenizer", "commits", "summary")
    bad = [f"missing {k}" for k in need if k not in doc]
    commits = doc.get("commits")
    if not isinstance(commits, list):
        if "commits" in doc:
            bad.append("commits not a list")
    else:
        for i, c in enumerate(commits):
            if not isinstance(c, dict):
                bad.append(f"commits[{i}] not an object")
                continue
            if not isinstance(c.get("sha"), str) or not c.get("sha"):
                bad.append(f"commits[{i}].sha not a sha")
            if not isinstance(c.get("tokens"), int):
                bad.append(f"commits[{i}].tokens not an int")
            if not isinstance(c.get("files"), int):
                bad.append(f"commits[{i}].files not an int")
    summary = doc.get("summary")
    if not isinstance(summary, dict):
        if "summary" in doc:
            bad.append("summary not an object")
    else:
        if not isinstance(summary.get("n"), int):
            bad.append("summary.n not an int")
        if not isinstance(summary.get("median_tokens"), (int, float)):
            bad.append("summary.median_tokens not a number")
    if doc.get("method") not in ("rco", "grep") and "method" in doc:
        bad.append(f"method {doc.get('method')!r} is not rco or grep")
    return bad


def _check_schema1(doc: dict) -> list[str]:
    """Fields of a schema-1 metrics document (used by summarize, not `check`)."""
    bad = [f"missing {k}" for k in FIELDS if k not in doc]
    for side in ("without_rco", "with_rco"):
        s = doc.get(side)
        if isinstance(s, dict):
            bad += [f"{side}.{k} not an int" for k in SIDE_FIELDS
                    if not isinstance(s.get(k), int)]
        elif side in doc:
            bad.append(f"{side} not an object")
    if doc.get("schema") != SCHEMA and "schema" in doc:
        bad.append(f"schema {doc.get('schema')!r} != {SCHEMA}")
    return bad


def load_file(path: Path) -> dict:
    """A usable schema-1 document, or UsageError."""
    try:
        text = textio.decode_outside(textio.read_outside(path))
    except OSError as e:
        raise UsageError(f"unreadable metrics {path}: {e}") from None
    if not text.strip():
        raise UsageError(f"unreadable metrics {path}: empty")
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise UsageError(f"unreadable metrics {path}: not JSON: {e}") from None
    bad = _check_schema1(doc)
    if bad:
        raise UsageError(f"unreadable metrics {path}: {bad[0]}")
    return doc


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


@dataclass(frozen=True)
class MetricsReport:
    doc: dict

    def to_obj(self) -> dict:
        return self.doc

    def to_markdown(self) -> str:
        pr = self.doc.get("pr")
        ratio = self.doc.get("ratio_tokens")
        lines = [
            "# rco metrics",
            "",
            f"- pr: {pr}",
            f"- changed files: {self.doc.get('changed_files')}",
            f"- bytes without / with: "
            f"{self.doc['without_rco']['bytes']} / {self.doc['with_rco']['bytes']}",
            f"- tokens without / with: "
            f"{self.doc['without_rco']['tokens']} / {self.doc['with_rco']['tokens']}",
            f"- ratio: {_fmt_ratio(ratio if isinstance(ratio, (int, float)) else None)}",
        ]
        return "\n".join(lines) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def read_map(path: str | None) -> str:
    """The `rco map` JSON given to metrics measure --map; "" without one or for an empty file."""
    if not path:
        return ""
    try:
        text = textio.decode_outside(textio.read_outside(path))
    except OSError as e:
        raise UsageError(f"unreadable map {path}: {e}") from None
    try:
        map_object(text)
    except ValueError as e:
        raise UsageError(f"{path} is not rco map JSON: {e}") from None
    return text
