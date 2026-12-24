"""Doc query reports, span rendering, and stale-doc detection."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Mapping, Sequence

from rco.core import textio
from rco.core.doclinks.index import Index, annotate_map, contracts_of_map, doc_files, merge, spans_by_contract
from rco.core.doclinks.mentions import doc_mentions
from rco.core.doclinks.types import Contract, Span, _LINKED_KINDS, is_doc_path, is_flag_text_path

# ------------------------------------------------------------ --doc-text

def span_text(files: Mapping[str, bytes], s: Span) -> str:
    lines = textio.decode_outside(files[s.path]).split("\n")
    return "\n".join(lines[s.start - 1:s.end])


def render_spans(files: Mapping[str, bytes], spans: Iterable[Span]) -> str:
    """Each span once, in path and line order: a `path:start-end` heading, then the lines verbatim.

    Overlapping or touching spans of one file are joined, so no line is shown twice."""
    parts = []
    for s in merge(spans):
        parts.append(f"#### {s.label()}\n{span_text(files, s)}")
    return "\n\n".join(parts) + ("\n" if parts else "")


# ------------------------------------------------------------ rco map --docs / --doc-text

def _node_spans(nodes: Iterable[Mapping]) -> list[Span]:
    return [Span(d["path"], d["start"], d["end"]) for n in nodes for d in n.get("docs") or ()]


def _pointer_line(n: Mapping) -> str:
    sig = f" {n['sig']}" if n.get("sig") else ""
    where = f"  ({n['path']})" if n.get("path") else ""
    docs = n.get("docs") or ()
    tail = ("  docs: " + ", ".join(Span(d["path"], d["start"], d["end"]).label() for d in docs)
            if docs else "")
    return f"- {n.get('kind', '')} {n.get('name', '')}{sig}{where}{tail}"


@dataclass(frozen=True)
class DocsReport:
    """A map or lookup answer with doc pointers on its nodes.

    JSON: the same object or list, each linked node with `docs: [{path, start, end}]`.
    With text (--doc-text), the answer is Markdown: one line per node with its pointers
    (a lookup), or the map's own Markdown (the plain map), then every linked span once,
    verbatim, under a `path:start-end` heading."""
    obj: object
    exit: object
    files: Mapping[str, bytes]
    text: bool = False
    base_markdown: str = ""

    def nodes(self) -> list[Mapping]:
        if isinstance(self.obj, list):
            return list(self.obj)
        from rco.core.maplookup import located
        return [n for n, _ in located(self.obj)]

    def to_obj(self) -> object:
        return self.obj

    def to_markdown(self) -> str:
        nodes = self.nodes()
        if isinstance(self.obj, list):
            head = "\n".join(_pointer_line(n) for n in nodes) if nodes else "(no nodes)"
        else:
            head = self.base_markdown.rstrip("\n")
        if not self.text:
            return head + "\n"
        body = render_spans(self.files, _node_spans(nodes))
        return head + "\n\n## Docs\n\n" + (body if body else "(no linked docs)\n")

    def exit_code(self):
        return self.exit


def answer(report, q, repo: Path, sha: str | None, args):
    """The map answer: maplookup.answer, or with --docs/--doc-text the DocsReport,
    or with --doc-refs the RefsReport (args: rco map's parsed arguments)."""
    from rco.core import maplookup
    docs, text = args.docs, args.doc_text
    if getattr(args, "doc_sync", False):
        from rco.core import docsync
        return docsync.run_doc_sync(
            report, repo, sha,
            getattr(args, "ignore", ()) or (),
            diff_base=getattr(args, "diff", None),
            strict=bool(getattr(args, "strict", False)),
        )
    if getattr(args, "diff", None) is not None or getattr(args, "strict", False):
        from rco.core.output import UsageError
        raise UsageError("--diff and --strict on rco map require --doc-sync")
    if args.doc_refs:
        from rco.store.facts import active as facts_active, scope as facts_scope
        if sha and facts_active() is None:  # the doc facts are kept in the facts store (card 1582)
            with facts_scope():
                return answer(report, q, repo, sha, args)
        files = doc_files(repo, sha, flag_text=True) if sha else {}
        flag_files = (files.subset(is_flag_text_path) if sha
                      else {p: b for p, b in files.items() if is_flag_text_path(p)})
        from rco.core.doclinks.refs import doc_refs
        return doc_refs(report.to_obj(), files, sha or "", flag_files)
    keep = search_filter(repo, args, q)
    if not (docs or text):
        return maplookup.answer(report, q, keep)
    return map_docs(report, q, repo, sha, text, keep)


def out_format(fmt: str, text: bool) -> str:
    """--doc-text is Markdown for a cold agent; otherwise the asked format."""
    return "markdown" if text else fmt


def search_filter(repo: Path, args, q):
    """the keep predicate for --search hits from the resolved [filters] policy; None otherwise."""
    if q is None or q.op != "search":
        return None
    from rco.core import filters
    cfg = filters.resolve_search_filters(
        repo,
        preset=getattr(args, "filter_preset", None),
        threshold=getattr(args, "threshold", None),
        class_thresholds=getattr(args, "class_threshold", ()) or (),
    )
    return filters.search_keep(cfg)


def map_docs(report, q, repo: Path, sha: str | None, text: bool, keep=None) -> DocsReport:
    """The map report (or the lookup q in it) with doc pointers on its nodes (card 1488)."""
    from rco.core.maplookup import _OPS, search
    obj = report.to_obj()
    files = doc_files(repo, sha) if sha else {}
    annotate_map(obj, files)
    if q is None:
        answer = obj
    elif q.op == "search":
        answer = search(obj, q.arg, keep)
    else:
        answer = _OPS[q.op](obj, q.arg)
    base_md = report.to_markdown() if (text and q is None) else ""
    return DocsReport(answer, report.exit_code(), files, text, base_md)


# ------------------------------------------------------------ rco diff --stale-docs

_STALE_OPS = ("removed", "changed")
# a removed or changed field (a TS option such as ServerOptions.warmup.ssrFiles) makes its docs
# stale too (card 1537); fields are not linked in rco map --docs
_STALE_KINDS = _LINKED_KINDS | {"field"}


def contract_of_key(key: str) -> Contract:
    """A diff change key `kind:path:qualname` as a Contract."""
    kind, rest = key.split(":", 1)
    path, qn = rest.split(":", 1)
    return Contract(kind, path, qn)


def _implied_commands(cs: Iterable[Contract]) -> list[Contract]:
    """The command a changed flag sits under, so its scope is known without the whole map."""
    return [Contract("command", c.path, c.qn.rsplit(" ", 1)[0]) for c in cs
            if c.kind == "flag" and " " in c.qn]


def _touched(span: Span, added: Mapping[str, tuple]) -> bool:
    lines = added.get(span.path)
    return bool(lines) and any(span.start <= n <= span.end for n in lines[0])


@dataclass(frozen=True)
class Stale:
    """A removed or changed contract and the linked doc spans the same diff did not touch."""
    op: str
    key: str
    kind: str
    path: str
    docs: tuple[Span, ...]

    def to_obj(self) -> dict:
        return {"op": self.op, "key": self.key, "kind": self.kind, "path": self.path,
                "docs": [d.to_obj() for d in self.docs]}


def stale_docs(repo: Path, base: str, head: str, changes) -> tuple[tuple[Stale, ...], dict]:
    """(stale entries, doc files at head) for the diff's removed and changed contracts.

    Docs are read at HEAD; a span is touched when HEAD added a line inside it."""
    from rco.core import gitread
    want = [c for c in changes if c.op in _STALE_OPS and c.kind in _STALE_KINDS]
    if not want:
        return (), {}
    cs = [contract_of_key(c.key) for c in want]
    ix = Index.build(cs + _implied_commands(cs), strict=True, kinds=_STALE_KINDS)
    files = doc_files(repo, head)
    by = spans_by_contract(ix.links(doc_mentions(files)))
    added = gitread.diff_lines(repo, base, head)
    out = []
    for ch, c in zip(want, cs):
        left = tuple(s for s in by.get(c, ()) if not _touched(s, added))
        if left:
            out.append(Stale(ch.op, ch.key, ch.kind, ch.path, left))
    return tuple(out), files


def with_stale(report, repo: Path, on: bool, text: bool):
    """The diff report, with `stale_docs` (and with --doc-text the span text) when asked."""
    from dataclasses import replace as _replace
    if not (on or text):
        return report
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:  # one facts store for the doc facts (card 1599)
        with facts_scope():
            return with_stale(report, repo, on, text)
    found, files = stale_docs(repo, report.base, report.head, report.changes)
    body = render_spans(files, [s for st in found for s in st.docs]) if text else ""
    return _replace(report, stale=found, stale_text=body)


def stale_markdown(found, text: str) -> list[str]:
    lines = ["", "## Docs this diff left untouched"]
    if not found:
        return lines + ["", "none: no removed or changed contract is named in an untouched doc span"]
    lines.append("")
    for st in found:
        lines.append(f"- {st.op.upper()} {st.kind} `{st.key.split(':', 2)[2]}` ({st.path}): "
                     + ", ".join(s.label() for s in st.docs))
    if text:
        lines += ["", "## Docs", "", text.rstrip("\n")]
    return lines
