"""Doc-to-contract links by exact name (card 1488). Deterministic, no model.

A contract is a map node with a name an agent types: a command, a flag, a
route, a class, a function or a method. A doc mention is that name written
as code: in backticks or a fenced block of a README or a docs/ Markdown
file, or in backticks inside a Python docstring. A link joins the two by
normalized name: flags and commands drop dashes, underscores and case
(`--dry-run`, `dry_run` and `dryRun` are one key), and a flag is scoped by
its command path, so `--repo` under `rco map` never links to `--repo`
under `rco diff`. Code names match exactly (case kept); a bare name with
more than MAX_CANDIDATES nodes is ambiguous and links to none.

A link is a pointer, never text: the doc file's path relative to the git
work-tree root (the same paths git ls-tree --full-tree gives, so a run from
a subdirectory gives the same answer) and the 1-based inclusive lines of
the span: the fenced block, the table row, the list item, the heading or
the paragraph that holds the mention. Span text is only read by
render_spans, for --doc-text, as raw Markdown with each span once.
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, Mapping, Sequence

from rco.core import textio

__all__ = ["Contract", "Index", "Link", "Mention", "Span", "doc_mentions", "is_doc_path", "norm"]

MAX_CANDIDATES = 3
_PY = ".py"  # Python docstrings are read with ast; `ci/x.py` and `x.py` name one script command
_LINKED_KINDS = frozenset({"command", "flag", "route", "class", "function", "method"})
_CODE_KINDS = frozenset({"class", "function", "method"})


@dataclass(frozen=True, slots=True, order=True)
class Span:
    """A doc span: path from the work-tree root, first and last line (1-based, inclusive)."""
    path: str
    start: int
    end: int

    def label(self) -> str:
        return f"{self.path}:{self.start}-{self.end}"

    def to_obj(self) -> dict:
        return {"path": self.path, "start": self.start, "end": self.end}


@dataclass(frozen=True, slots=True)
class Mention:
    """One name written as code in a doc span."""
    raw: str                       # the token as written: `--dry-run`, `Foo.bar()`, `/users`
    span: Span
    words: tuple[str, ...] = ()    # plain words before the token in the same code chunk
    heading: tuple[str, ...] = ()  # plain words of the nearest heading's code
    fenced: bool = False           # inside a fenced block
    python: bool = False           # a Python fence or a docstring
    alone: bool = False            # the only token of its code chunk
    near: tuple[str, ...] = ()     # plain words of the earlier code chunks in the same span
    code: bool = False             # a fence in a programming language: bare names are code names


@dataclass(frozen=True, slots=True)
class Contract:
    """A linkable map node: kind, file path, qualname within the file, its lines when known."""
    kind: str
    path: str
    qn: str
    lines: tuple[int, int] | None = None
    attrs: tuple[tuple[str, str], ...] = ()

    @property
    def name(self) -> str:
        if self.kind in ("command", "flag"):
            return self.qn.rsplit(" ", 1)[-1]
        return self.qn.rsplit(".", 1)[-1]


@dataclass(frozen=True, slots=True)
class Link:
    contract: Contract
    mention: Mention


def norm(name: str) -> str:
    """The flag/command key: no leading dashes, no `-` or `_`, lower case."""
    return name.lstrip("-").replace("-", "").replace("_", "").lower()


def _word(w: str) -> str:
    """A command word as docs write it: `ci/queue_batch.py` and `queue_batch.py` are one."""
    return norm(w.rsplit("/", 1)[-1]) if w.endswith(_PY) else norm(w)


def is_doc_path(path: str) -> bool:
    """A README (any directory) or a Markdown file under a docs/ directory."""
    base = path.rsplit("/", 1)[-1].lower()
    if base.startswith("readme") and (base.endswith((".md", ".markdown")) or "." not in base):
        return True
    return ("/" + path).lower().find("/docs/") >= 0 and base.endswith((".md", ".markdown"))


# ------------------------------------------------------------ doc mentions

_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)")
_HEAD = re.compile(r"^\s{0,3}#{1,6}\s")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_ROW = re.compile(r"^\s*\|")
_TICK = re.compile(r"(`+)(.+?)\1")
_TOKEN = re.compile(r"(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|ANY)\s+/[^\s`'\"),]*"
                    r"|--?[A-Za-z][\w-]*"
                    r"|/[A-Za-z{<:][^\s`'\"),]*"
                    r"|[A-Za-z_][\w./-]*")
_PY_FENCES = frozenset({"python", "py", "pycon", "python3"})
_TEXT_FENCES = frozenset({  # a fence tagged one of these is output or a command line, not code
    "sh", "bash", "shell", "zsh", "fish", "console", "terminal", "powershell", "ps1", "cmd", "bat",
    "text", "txt", "plain", "diff", "log", "output", "http", "mermaid"})


def _chunk_mentions(text: str, span: Span, heading: tuple[str, ...], fenced: bool,
                    python: bool, near: tuple[str, ...] = (),
                    code: bool = False) -> Iterator[Mention]:
    words: list[str] = []
    found = list(_TOKEN.finditer(text))
    for m in found:
        tok = m.group(0).rstrip(".:,;")
        after = text[m.end():m.end() + 1]
        if after == "(" and not tok.startswith("-"):
            tok += "()"
        yield Mention(tok, span, tuple(words), heading, fenced, python, len(found) == 1, near, code)
        if not tok.startswith(("-", "/")) and not tok.endswith("()"):
            words.append(_word(tok))


def _block_end(lines: list[str], i: int, item: bool) -> int:
    """Last line index of the paragraph (or list item) that starts at or holds line i."""
    j = i
    while j + 1 < len(lines):
        nxt = lines[j + 1]
        if not nxt.strip() or _HEAD.match(nxt) or _FENCE.match(nxt) or _ROW.match(nxt):
            break
        if _ITEM.match(nxt):
            break
        if item and not nxt.startswith((" ", "\t")):
            break
        j += 1
    return j


def _item_start(lines: list[str], i: int) -> tuple[int, bool]:
    """(first line index, is a list item) of the block that holds line i."""
    if _ITEM.match(lines[i]):
        return i, True
    k = i
    while k > 0 and lines[k][:1] in (" ", "\t") and lines[k - 1].strip() \
            and not _HEAD.match(lines[k - 1]) and not _FENCE.match(lines[k - 1]):
        k -= 1
        if _ITEM.match(lines[k]):
            return k, True
    return _block_start(lines, i), False


def _block_start(lines: list[str], i: int) -> int:
    j = i
    while j > 0:
        prev = lines[j - 1]
        if (not prev.strip() or _HEAD.match(prev) or _FENCE.match(prev) or _ROW.match(prev)
                or _ITEM.match(lines[j])):
            break
        j -= 1
    return j


def markdown_mentions(path: str, text: str) -> list[Mention]:
    """Every name written as code in a Markdown file, with the span that holds it."""
    lines = text.split("\n")
    out: list[Mention] = []
    heading: tuple[str, ...] = ()
    i = 0
    while i < len(lines):
        ln = lines[i]
        f = _FENCE.match(ln)
        if f:
            mark, lang = f.group(1), f.group(2).lower()
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith(mark):
                j += 1
            end = min(j, len(lines) - 1)
            span = Span(path, i + 1, end + 1)
            for body in lines[i + 1:end if j < len(lines) else end + 1]:
                out.extend(_chunk_mentions(body, span, heading, True, lang in _PY_FENCES, (),
                                           bool(lang) and lang not in _TEXT_FENCES))
            i = end + 1
            continue
        if _HEAD.match(ln):
            heading = tuple(w for c in _TICK.finditer(ln) for w in _plain_words(c.group(2)))
            span = Span(path, i + 1, i + 1)
        elif "`" not in ln:
            i += 1
            continue
        elif _ROW.match(ln):
            span = Span(path, i + 1, i + 1)
        else:
            s, item = _item_start(lines, i)
            e = _block_end(lines, s, item)
            span = Span(path, s + 1, e + 1)
            out.extend(_span_mentions([lines[li] for li in range(s, e + 1)], span, heading))
            i = e + 1
            continue
        out.extend(_span_mentions([ln], span, heading))
        i += 1
    return out


def _span_mentions(lines: list[str], span: Span, heading: tuple[str, ...]) -> list[Mention]:
    """Mentions of the backtick chunks of one span; each chunk knows the earlier chunks' words
    (`rco pack` refuses `--budget`: the flag is read under `rco pack`)."""
    out: list[Mention] = []
    near: list[str] = []
    for ln in lines:
        for c in _TICK.finditer(ln):
            out.extend(_chunk_mentions(c.group(2), span, heading, False, False, tuple(near)))
            near.extend(_plain_words(c.group(2)))
    return out


def _plain_words(text: str) -> list[str]:
    return [_word(t) for t in _TOKEN.findall(text) if not t.startswith(("-", "/"))]


def docstring_mentions(path: str, text: str) -> list[Mention]:
    """Names in backticks inside the Python docstrings of a file (module, class, def)."""
    if "`" not in text:
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    out: list[Mention] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        if not body or not isinstance(body[0], ast.Expr):
            continue
        c = body[0].value
        if not (isinstance(c, ast.Constant) and isinstance(c.value, str)) or "`" not in c.value:
            continue
        span = Span(path, c.lineno, c.end_lineno or c.lineno)
        for t in _TICK.finditer(c.value):
            out.extend(_chunk_mentions(t.group(2), span, (), False, True))
    return out


def _mentions_of(path: str, data: bytes) -> list[Mention]:
    if is_doc_path(path):
        return markdown_mentions(path, textio.decode_outside(data))
    if path.endswith(_PY):
        return docstring_mentions(path, textio.decode_outside(data))
    return []


def _mention_obj(m: Mention) -> list:
    return [m.raw, m.span.start, m.span.end, list(m.words), list(m.heading), m.fenced, m.python,
            m.alone, list(m.near), m.code]


def _mention_of(path: str, o: list) -> Mention:
    return Mention(o[0], Span(path, o[1], o[2]), tuple(o[3]), tuple(o[4]), o[5], o[6], o[7],
                   tuple(o[8]), o[9])


def doc_mentions(files: Mapping[str, bytes]) -> list[Mention]:
    """Mentions in every doc file and Python docstring of files (path -> bytes).

    For a Sources, each file's mentions are kept by its blob id (card 1582), so a file
    with stored mentions is not read."""
    from rco.core.sources import Sources
    from rco.core.views import DocReader
    out: list[Mention] = []
    want = [p for p in sorted(files) if is_doc_path(p) or p.endswith(_PY)]
    if isinstance(files, Sources):  # every file's mentions in one cache batch (card 1599);
        # the files with no stored mentions are read in one git call
        got = files.reader.like(DocReader).views(
            "doc_mentions", {p: [p, files.blob(p)] for p in want},
            lambda p: [_mention_obj(m) for m in _mentions_of(p, files[p])],
            code=(__name__,), prefetch=files.fetch)
        for path in want:
            out.extend(_mention_of(path, o) for o in got[path])
        return out
    for path in want:
        out.extend(_mentions_of(path, files[path]))
    return out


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
                if c.kind in _CODE_KINDS and c.lines and m.span.path == c.path \
                        and c.lines[0] <= m.span.start <= c.lines[1]:
                    continue  # a docstring naming its own node is not a link
                out.append(Link(c, m))
        return out


def _distinct(name: str) -> bool:
    """A name no prose word is: snake_case, or two capitals (`PackReport`, `diffMaps`)."""
    core = name.strip("_")
    return "_" in core or sum(ch.isupper() for ch in core) >= 2 or (
        any(ch.isupper() for ch in core[1:]))


def _fixture(path: str) -> bool:
    parts = path.split("/")[:-1]
    return any(p in ("tests", "test", "fixtures", "testdata", "spec") for p in parts)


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
            and (is_doc_path(e.path) or e.path.endswith(_PY)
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
        return doc_refs(report.to_obj(), files, sha or "", flag_files)
    if not (docs or text):
        return maplookup.answer(report, q)
    return map_docs(report, q, repo, sha, text)


def out_format(fmt: str, text: bool) -> str:
    """--doc-text is Markdown for a cold agent; otherwise the asked format."""
    return "markdown" if text else fmt


def map_docs(report, q, repo: Path, sha: str | None, text: bool) -> DocsReport:
    """The map report (or the lookup q in it) with doc pointers on its nodes (card 1488)."""
    from rco.core.maplookup import _OPS
    obj = report.to_obj()
    files = doc_files(repo, sha) if sha else {}
    annotate_map(obj, files)
    answer = obj if q is None else _OPS[q.op](obj, q.arg)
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
        if m.span.path.endswith(_PY):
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


_FLAG_TEXT_SUFFIX = (".md", ".markdown", ".1")
_COMPLETION_DIRS = frozenset({"complete", "completion", "completions"})


def _completion_path(path: str) -> bool:
    """A file in a completion directory (ripgrep's crates/core/flags/complete/rg.zsh)."""
    return any(p.lower() in _COMPLETION_DIRS for p in path.split("/")[:-1])


def is_flag_text_path(path: str) -> bool:
    """A file that can tell a user about a flag: Markdown, a file in a completion directory,
    a man page."""
    base = path.rsplit("/", 1)[-1].lower()
    return (base.endswith(_FLAG_TEXT_SUFFIX) or _completion_path(path)) and not _fixture(path)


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
                              code=(__name__,))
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
        code=(__name__,), prefetch=files.fetch)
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
