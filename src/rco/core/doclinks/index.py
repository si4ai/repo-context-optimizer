"""Match doc mentions to map contracts and annotate map objects."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from rco.core.doclinks.mentions import doc_mentions
from rco.registry import is_doc_comment_path
from rco.core.doclinks.types import (
    Contract,
    Link,
    MAX_CANDIDATES,
    Mention,
    Span,
    _CODE_KINDS,
    _LINKED_KINDS,
    _PY,
    _fixture,
    _word,
    is_flag_text_path,
    is_doc_path,
    norm,
)

# ------------------------------------------------------------ the index

@dataclass
class Index:
    """Contracts by key, and the links each mention makes."""
    commands: dict[tuple[str, ...], list[Contract]] = field(default_factory=lambda: defaultdict(list))
    flags: dict[str, list[Contract]] = field(default_factory=lambda: defaultdict(list))
    code: dict[str, list[Contract]] = field(default_factory=lambda: defaultdict(list))
    qualified: dict[str, list[Contract]] = field(default_factory=lambda: defaultdict(list))
    routes: dict[str, list[Contract]] = field(default_factory=lambda: defaultdict(list))
    contracts: list[Contract] = field(default_factory=list)
    strict: bool = False  # a flag links only under a command its line or heading names

    @classmethod
    def build(cls, contracts: Iterable[Contract], modules: Mapping[str, str] | None = None,
              strict: bool = False, kinds: frozenset[str] = _LINKED_KINDS) -> "Index":
        ix = cls(strict=strict)
        for c in contracts:
            if c.kind not in kinds:
                continue
            ix.contracts.append(c)
            if c.kind == "command":
                ix.commands[tuple(_word(w) for w in c.qn.split())].append(c)
            elif c.kind == "flag":
                ix.flags[norm(c.name)].append(c)
            elif c.kind == "route":
                path = c.qn.split(" ", 1)[-1]
                if len(path) > 1:
                    ix.routes[path].append(c)
            else:
                ix.code[c.name].append(c)
                if "." in c.qn:
                    ix.qualified[c.qn].append(c)
                mod = (modules or {}).get(c.path)
                if mod:
                    ix.qualified[f"{mod}.{c.qn}"].append(c)
        return ix

    def _command_in(self, words: tuple[str, ...]) -> tuple[str, ...] | None:
        """The longest known command path that ends the words."""
        for n in range(min(len(words), 6), 0, -1):
            tail = words[-n:]
            if tail in self.commands:
                return tail
        return None

    def resolve(self, m: Mention) -> list[Contract]:
        tok = m.raw
        if tok.startswith("-"):
            return self._flag(norm(tok), m)
        if tok.startswith("/") or tok.split(" ", 1)[0] in _METHODS:
            return self._route(tok)
        flag = self._flag(norm(tok), m, scoped_only=True) if _distinct(tok) else []
        return self._command(m) + self._name(m) + flag

    def _flag(self, key: str, m: Mention, scoped_only: bool = False) -> list[Contract]:
        """A flag by key under the command its chunk or heading names; unscoped, only a
        dashed flag that one command owns. `dry_run` in prose needs the command scope."""
        cands = self.flags.get(key, [])
        if not cands:
            return []
        for scope in (m.words, m.near, m.heading):
            cmd = self._command_in(scope)
            if cmd is not None:
                return [c for c in cands if tuple(_word(w) for w in c.qn.split()[:-1]) == cmd]
        if scoped_only or self.strict:
            return []
        owners = {c.qn.rsplit(" ", 1)[0] for c in cands}
        return list(cands) if len(owners) == 1 else []

    def _route(self, tok: str) -> list[Contract]:
        parts = tok.split(" ", 1)
        if len(parts) == 2 and parts[0] in _METHODS:
            hits = self.routes.get(parts[1], [])
            same = [c for c in hits if c.qn.split(" ", 1)[0] in (parts[0], "ANY")]
            return same or hits
        return list(self.routes.get(tok, []))

    def _command(self, m: Mention) -> list[Contract]:
        if m.raw.endswith("()") or ("." in m.raw and not m.raw.endswith(_PY)):
            return []
        words = m.words + (_word(m.raw),)
        for n in range(min(len(words), 6), 1, -1):  # a path of 2+ words: `rco map`
            got = self.commands.get(words[-n:])
            if got:
                return list(got)
        if m.alone:  # a one-word command only alone in its chunk
            return list(self.commands.get((_word(m.raw),), []))
        return []

    def _name(self, m: Mention) -> list[Contract]:
        tok = m.raw[:-2] if m.raw.endswith("()") else m.raw
        if m.fenced and not m.python and not (m.code and self.strict) and not m.raw.endswith("()") and "." not in tok:
            return []  # a bare word in a shell block is not a code name
        if "." in tok and not tok.endswith(_PY):
            parts = tok.split(".")
            for n in range(len(parts), 1, -1):
                got = self.qualified.get(".".join(parts[-n:]))
                if got and len(got) <= MAX_CANDIDATES:
                    return list(got)
            tok = parts[-1]
        called = m.raw.endswith("()")
        if not (called or _distinct(tok)):
            return []  # `load`, `Module`, `name`: a word, not one node
        got = [c for c in self.code.get(tok, []) if called or c.kind != "method" or _distinct(tok)]
        return list(got) if 0 < len(got) <= MAX_CANDIDATES else []

    def links(self, mentions: Iterable[Mention]) -> list[Link]:
        out = []
        for m in mentions:
            for c in _near(self.resolve(m), m.span.path):
                if c.kind in _CODE_KINDS and m.span.path == c.path \
                        and (not c.lines or c.lines[0] <= m.span.start <= c.lines[1]):
                    continue  # a docstring naming its own node, or a node of its file whose lines are unknown
                out.append(Link(c, m))
        return out


def _distinct(name: str) -> bool:
    """A name no prose word is: snake_case, or two capitals (`PackReport`, `diffMaps`)."""
    core = name.strip("_")
    return "_" in core or sum(ch.isupper() for ch in core) >= 2 or (
        any(ch.isupper() for ch in core[1:]))




def _near(cands: list[Contract], doc: str) -> list[Contract]:
    """Drop test and fixture contracts unless the doc sits in the same top directory."""
    keep = [c for c in cands if not _fixture(c.path)
            or c.path.split("/", 1)[0] == doc.split("/", 1)[0] and "/" in doc]
    return keep


_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "ANY"})


def spans_by_contract(links: Iterable[Link]) -> dict[Contract, tuple[Span, ...]]:
    acc: dict[Contract, set[Span]] = defaultdict(set)
    for ln in links:
        acc[ln.contract].add(ln.mention.span)
    return {c: merge(s) for c, s in acc.items()}


def merge(spans: Iterable[Span]) -> tuple[Span, ...]:
    """Sorted spans with overlapping or touching spans of one file joined (17-17 + 18-20 = 17-20)."""
    out: list[Span] = []
    for s in sorted(set(spans)):
        if out and out[-1].path == s.path and s.start <= out[-1].end + 1:
            if s.end > out[-1].end:
                out[-1] = Span(s.path, out[-1].start, s.end)
            continue
        out.append(s)
    return tuple(out)


# ------------------------------------------------------------ map JSON

def contracts_of_map(map_obj: Mapping) -> Iterator[tuple[dict, Contract]]:
    """Every node of a map JSON object with the Contract it is (qualname from its parents)."""
    def go(nodes, file: str, prefix: str, pkind: str) -> Iterator[tuple[dict, Contract]]:
        for n in nodes:
            here = n.get("path") or file
            kind = n.get("kind", "")
            name = n.get("name", "")
            if kind in ("file", "pymodule", "srcmodule"):
                qn, nxt = "", ""
            elif kind == "flag" and pkind == "command":
                qn = f"{prefix} {name}"
            elif kind == "command":
                qn = name  # a command's name is its full path (`rco map`)
            else:
                qn = f"{prefix}.{name}" if prefix and pkind not in ("command",) else name
            lines = n.get("lines")
            attrs = n.get("attrs") or {}
            c = Contract(kind, here, qn, tuple(lines) if lines else None,
                         tuple(sorted((str(k), str(v)) for k, v in attrs.items())))
            yield n, c
            nxt = qn if kind not in ("file", "pymodule", "srcmodule") else ""
            yield from go(n.get("children") or (), here, nxt, kind)
    for t in map_obj.get("trees", ()):
        yield from go(t["nodes"], "", "", "")
    for f in map_obj.get("parts", ()):
        yield from go(f["nodes"], f["path"], "", "")


def modules_of_map(map_obj: Mapping) -> dict[str, str]:
    """file path -> its Python module name, from the map's trees."""
    out: dict[str, str] = {}
    for t in map_obj.get("trees", ()):
        for n in t["nodes"]:
            if n.get("kind") == "pymodule" and n.get("path"):
                out[n["path"]] = n.get("module") or t.get("module") or ""
    return out


def doc_files(repo: Path, sha: str, flag_text: bool = False):
    """path -> bytes of every doc file and Python file at sha (paths from the work-tree root).

    With flag_text, the Markdown, shell completion and man page files too (card 1544).
    A Sources: a file is read from git only when something asks for its text (card 1582)."""
    from rco.core import gitread
    from rco.core.sources import Sources
    ents = [e for e in gitread.ls_tree(repo, sha)
            if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)
            and (is_doc_path(e.path) or e.path.endswith(_PY) or is_doc_comment_path(e.path)
                 or (flag_text and is_flag_text_path(e.path)))]
    return Sources(repo, ents)


def annotate_map(map_obj: dict, files: Mapping[str, bytes]) -> dict[Contract, tuple[Span, ...]]:
    """Add `docs: [{path, start, end}]` to every linked node of map_obj, in place."""
    pairs = list(contracts_of_map(map_obj))
    ix = Index.build((c for _, c in pairs), modules_of_map(map_obj))
    by = spans_by_contract(ix.links(doc_mentions(files)))
    for n, c in pairs:
        spans = by.get(c)
        if spans:
            n["docs"] = [s.to_obj() for s in spans]
    return by
