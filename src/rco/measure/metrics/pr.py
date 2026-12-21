"""PR-level token-efficiency measurement and rco-metrics.json generation."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping, Sequence

from rco import __version__
from rco.core import gitread, textio
from rco.core.imports import file_graph
from rco.core.output import note
from rco.core.reader import BaseReader
from rco.measure.meter import (arms, interface_changed, map_is_skipped, map_object,
                               merge_graphs, read_set)

SCHEMA = 1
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
