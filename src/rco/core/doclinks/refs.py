"""Dead-reference checks, flag mentions, and doc_refs reports."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rco.core import textio
from rco.core.doclinks.index import (
    Index,
    contracts_of_map,
    doc_files,
    modules_of_map,
    spans_by_contract,
)
from rco.core.doclinks.mentions import _FENCE, _HEAD, _TICK, _TOKEN, doc_mentions
from rco.core.doclinks.query import out_format
from rco.core.doclinks.types import (
    Contract,
    Span,
    _LINKED_KINDS,
    _PY,
    _fixture,
    _word,
    _completion_path,
    is_doc_path,
    is_flag_text_path,
    norm,
)

# ------------------------------------------------------------ rco map --doc-refs

_ROOT_SKIP = frozenset({"help", "h", "version"})
_SUBWORD = re.compile(r"^[a-z][a-z0-9-]*$")


def _public(c: Contract) -> bool:
    return not _fixture(c.path) and not any(p.startswith("_") for p in re.split(r"[ .]", c.qn)
                                            if p and not p.startswith("-"))


def dead_refs(ix: Index, mentions: Iterable[Mention]) -> list[tuple[str, str, Span]]:
    """(name as written, command it was read under, span) for Markdown mentions of a flag
    or subcommand the named command does not have. A flag counts only right after the
    whole command in the same code chunk (`tool run --force`), and a flag of the command or
    of any command above it is owned (inherited global flags). Docstrings are not checked."""
    roots = {k[0] for k in ix.commands if len(k) == 1 and any(
        len(o) > 1 and o[0] == k[0] for o in ix.commands)}
    out = []
    for m in mentions:
        if not is_doc_path(m.span.path):
            continue
        if m.raw.startswith("--"):
            key = norm(m.raw)
            cmd = m.words if m.words in ix.commands else None
            if key in _ROOT_SKIP or cmd is None:
                continue  # only `cmd sub --flag` with the whole known command right before it
            owned = {norm(c.name) for cs in ix.flags.values() for c in cs
                     if tuple(_word(w) for w in c.qn.split()[:-1]) == cmd[:len(c.qn.split()) - 1]}
            if owned and key not in owned:
                out.append((m.raw, " ".join(cmd), m.span))
        elif len(m.words) == 1 and m.words[0] in roots and _SUBWORD.match(m.raw) \
                and (m.words[0], _word(m.raw)) not in ix.commands:
            out.append((m.raw, m.words[0], m.span))
    return out


def sections(path: str, text: str) -> list[Span]:
    """The heading sections of a Markdown file (a heading to the line before the next one)."""
    lines = text.split("\n")
    starts, fence = [], None
    for i, ln in enumerate(lines):
        f = _FENCE.match(ln)
        if f:
            fence = None if fence and ln.lstrip().startswith(fence) else (fence or f.group(1))
            continue
        if fence is None and _HEAD.match(ln):
            starts.append(i)
    if not starts or starts[0] != 0:
        starts.insert(0, 0)
    ends = [s - 1 for s in starts[1:]] + [len(lines) - 1]
    return [Span(path, a + 1, b + 1) for a, b in zip(starts, ends) if any(
        lines[k].strip() for k in range(a, b + 1))]


@dataclass(frozen=True)
class RefsReport:
    """rco map --doc-refs: dead doc references, undocumented CLI contracts, link coverage."""
    sha: str
    dead: tuple
    undocumented: tuple
    contracts: dict
    sections: dict
    flag_mentions: tuple = ()

    def to_obj(self) -> dict:
        return {"schema": "rco.docrefs/1", "sha": self.sha,
                "dead": [{"name": n, "command": c, "at": s.to_obj()} for n, c, s in self.dead],
                "undocumented": [{"kind": c.kind, "name": c.qn, "path": c.path}
                                 for c in self.undocumented],
                "flag_mentions": [{"name": c.qn, "path": c.path,
                                   "mentions": [m.to_obj() for m in ms]}
                                  for c, ms in self.flag_mentions],
                "coverage": {"contracts": self.contracts, "sections": self.sections}}

    def to_markdown(self) -> str:
        out = [f"# rco doc refs  (sha={self.sha[:12]})", "",
               f"## Dead references ({len(self.dead)})", ""]
        out += [f"- `{n}` under `{c}`: {s.label()}" for n, c, s in self.dead] or ["none"]
        out += ["", f"## Undocumented commands and flags ({len(self.undocumented)})", ""]
        out += [f"- {c.kind} `{c.qn}` ({c.path})" for c in self.undocumented] or ["none"]
        fm = self.flag_mentions
        out += ["", f"## Flag mentions ({len(fm)})", ""]
        out += [f"- flag `{c.qn}` ({c.path}): "
                + (", ".join(f"{m.path}:{m.start}" for m in ms) if ms else "no mention outside its definition")
                for c, ms in fm] or ["none"]
        out += ["", "## Coverage", "", "| language | public contracts | with an exact doc link |",
                "|---|---|---|"]
        out += [f"| {lang} | {v['total']} | {v['linked']} |" for lang, v in self.contracts.items()]
        sec = self.sections
        out += ["", f"Doc sections: {sec['total']}, with an exact link: {sec['linked']}"]
        return "\n".join(out) + "\n"

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.OK



def _flag_spellings(c: Contract) -> list[tuple[str, bool]]:
    """(spelling, dashed) a user-facing file can write this flag as: `--long`, its negation,
    and in completion files the bare long name (`'(long-name)'` in a zsh completion)."""
    names = [c.name]
    neg = dict(c.attrs).get("negated")
    if neg:
        names.append(neg)
    out = [(n if n.startswith("-") else "--" + n, True) for n in names]
    out += [(n.lstrip("-"), False) for n in names if len(n.lstrip("-")) > 1]
    return out


def flag_mentions(flags: Iterable[Contract], files: Mapping[str, bytes]) -> list[tuple[Contract, tuple[Span, ...]]]:
    """Each flag contract with the lines outside its own file and the tests that write it
    (card 1544). A dashed spelling matches as a whole flag; a bare name only in a completion
    file, as a whole word."""
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    if isinstance(files, Sources):  # kept by the files' blob ids and the flags (card 1582)
        fl = sorted(set(flags), key=lambda c: (c.path, c.qn))
        got = files.reader.like(DocReader).cached("flag_mentions",
                              [files.key(), [[c.path, c.qn, [list(a) for a in c.attrs]] for c in fl]],
                              lambda: [[[s.path, s.start, s.end] for s in hits]
                                       for _, hits in _flag_mentions(fl, files)],
                              code=(__package__,))
        return [(c, tuple(Span(*h) for h in hs)) for c, hs in zip(fl, got)]
    return _flag_mentions(flags, files)


def _flag_mentions(flags: Iterable[Contract], files: Mapping[str, bytes]) -> list[tuple[Contract, tuple[Span, ...]]]:
    import bisect
    fl = sorted(set(flags), key=lambda c: (c.path, c.qn))
    dashed: dict[str, list[int]] = {}
    bare: dict[str, list[int]] = {}
    for i, c in enumerate(fl):
        for spelling, d in _flag_spellings(c):
            (dashed if d else bare).setdefault(spelling, []).append(i)

    def whole(names: Iterable[str]):
        alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        return re.compile(r"(?<![\w-])(" + alt + r")(?![\w-])") if alt else None

    # one pass over each file for all flags: a token is matched once, by its whole spelling
    rx_dashed, rx_bare = whole(dashed), whole(bare)
    hits: list[set[Span]] = [set() for _ in fl]
    for p, b in sorted(files.items()):
        text = textio.decode_outside(b)
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        for rx, by in ((rx_dashed, dashed), (rx_bare, bare if _completion_path(p) else None)):
            if rx is None or by is None:
                continue
            for m in rx.finditer(text):
                line = bisect.bisect_right(starts, m.start())
                for i in by[m.group(1)]:
                    if fl[i].path != p:  # the flag's own definition
                        hits[i].add(Span(p, line, line))
    return [(c, tuple(sorted(h))) for c, h in zip(fl, hits)]


def _sections_all(files: Mapping[str, bytes], docs: Sequence[str]) -> list[Span]:
    """The heading sections of every doc path in docs, in order."""
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    if not isinstance(files, Sources):
        return [s for p in docs for s in sections(p, textio.decode_outside(files[p]))]
    # one batch for every doc, not one cached() per doc (card 1601); same view, key and code
    got = files.reader.like(DocReader).views(
        "doc_sections", {p: [p, files.blob(p)] for p in docs},
        lambda p: [[s.start, s.end] for s in sections(p, textio.decode_outside(files[p]))],
        code=(__package__,), prefetch=files.fetch)
    return [Span(p, a, b) for p in docs for a, b in got[p]]


def doc_refs(map_obj: dict, files: Mapping[str, bytes], sha: str,
             flag_files: Mapping[str, bytes] | None = None) -> RefsReport:
    from rco.registry import lang_of
    pairs = list(contracts_of_map(map_obj))
    cs = [c for _, c in pairs if c.kind in _LINKED_KINDS]
    ix = Index.build(cs, modules_of_map(map_obj))
    ms = doc_mentions(files)
    links = ix.links(ms)
    by = spans_by_contract(links)
    pub = sorted({c for c in cs if _public(c)}, key=lambda c: (c.path, c.kind, c.qn))
    fl = [c for c in cs if c.kind == "flag" and not _fixture(c.path)]
    fm = tuple(flag_mentions(fl, flag_files or {}))
    # a trait-declared flag is documented when a user-facing file mentions it (card 1544)
    named = {c for c, hits in fm if hits and dict(c.attrs).get("decl") == "name_long"}
    undoc = tuple(c for c in pub if c.kind in ("command", "flag") and c not in by and c not in named)
    cov: dict[str, dict[str, int]] = {}
    for c in pub:
        row = cov.setdefault(lang_of(c.path) or "other", {"total": 0, "linked": 0})
        row["total"] += 1
        row["linked"] += c in by
    linked_at = defaultdict(list)
    for ln in links:
        linked_at[ln.mention.span.path].append(ln.mention.span)
    secs = _sections_all(files, [p for p in sorted(files) if is_doc_path(p)])
    hit = sum(1 for s in secs if any(t.start <= s.end and s.start <= t.end
                                     for t in linked_at.get(s.path, ())))
    dead = tuple(sorted(set(dead_refs(ix, ms)), key=lambda d: (d[2], d[0])))
    return RefsReport(sha, dead, undoc, dict(sorted(cov.items())),
                      {"total": len(secs), "linked": hit}, fm)


def map_format(args, q) -> str:
    """The output format of `rco map`.

    An explicit --format wins. Otherwise `rco map --for FILE...`, which an agent reads
    whole before editing those files, is Markdown; the whole-repo map and the
    --list/--search/--get lookups, which callers slice by field, stay JSON.
    --doc-text is always Markdown.
    """
    if args.doc_text or args.format_given:
        return out_format(args.format, args.doc_text)
    if getattr(args, "doc_sync", False):
        return "markdown"
    if args.for_paths and q is None and not args.doc_refs:
        return "markdown"
    return args.format

