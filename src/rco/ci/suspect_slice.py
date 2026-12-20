"""symbol-level slices of the files rco suspects flags (for RCO 0.3.3).

A file-level slice sends every flagged file whole to a reviewer. A symbol-level
slice sends only the code around each finding:

- a file of SMALL_FILE lines or fewer is sent whole;
- in Python, the innermost function, method or class that holds the finding
  line (from the ast module), plus the same-file functions that call it or
  that it calls (1 hop), and the module's leading imports when they are short;
- in another code file with braces (JavaScript, TypeScript, Go, Rust, Java and similar), the same, with
  symbol spans read from the code mask of rco.lang.engine (strings and
  comments blanked, brace depth known);
- in any other file, or for a finding outside every symbol, WINDOW lines
  either side of the finding.

ranges that overlap or touch merge. A file keeps at most MAX_FILE_LINES lines
and the whole slice at most MAX_TOTAL_LINES: 1-hop neighbours go first, then
wide symbols shrink to a window around their findings. Every finding line
stays in the slice. Output blocks are headed "=== path:start-end" with the
file's own 1-based line numbers.

    from rco.ci.suspect_slice import slice_texts
    sl = slice_texts(texts, hits)          # texts: path -> text, hits: path -> [lines]
    sl.text, sl.ranges, sl.lines
"""
from __future__ import annotations

import ast
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

SMALL_FILE = 80
WINDOW = 20
HEADER_LINES = 40
MAX_FILE_LINES = 400
MAX_TOTAL_LINES = 4000


@dataclass(frozen=True, slots=True)
class Sym:
    name: str
    kind: str            # function, method, class, block
    start: int           # 1-based, inclusive (decorators and attributes above included)
    end: int
    calls: frozenset[str] = frozenset()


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


# ------------------------------------------------------------------ symbols


def _above(lines: list[str], start: int) -> int:
    """extend a symbol's first line upward over decorators and attributes right above it."""
    while start > 1:
        t = lines[start - 2].strip()
        if t.startswith("@") or (t.startswith("#[") and t.endswith("]")):
            start -= 1
        else:
            break
    return start


def python_symbols(text: str) -> list[Sym] | None:
    """Functions, methods and classes of a Python file with their line spans; None if it does not parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    lines = text.split("\n")
    out: list[Sym] = []

    def calls_of(node: ast.AST) -> frozenset[str]:
        got = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name):
                    got.add(f.id)
                elif isinstance(f, ast.Attribute):
                    got.add(f.attr)
        return frozenset(got)

    def walk(node: ast.AST, inside_class: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_class = isinstance(child, ast.ClassDef)
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                end = child.end_lineno or child.lineno
                kind = "class" if is_class else ("method" if inside_class else "function")
                out.append(Sym(child.name, kind, _above(lines, start), end, calls_of(child)))
                walk(child, is_class)
            else:
                walk(child, inside_class)

    walk(tree, False)
    return out


_JS_FUNC = re.compile(r"\bfunction\b\s*\*?\s*([\w$]*)\s*(?:<[^<>]*(?:<[^<>]*>[^<>]*)*>)?\s*\(")
_JS_ARROW = re.compile(r"([\w$]+)\s*=\s*(?:async\s+)?(?:\([^()]*\)|[\w$]+)\s*(?::\s*[^=]*?)?=>")
_JS_METHOD = re.compile(r"(?:^|[\n;{}])\s*(?:(?:static|async|get|set|public|private|protected|readonly|override)\s+)*"
                        r"\*?\s*([\w$#]+)\s*(?:<[^<>]*>)?\s*\(")
_JS_CLASS = re.compile(r"\b(?:class|interface|namespace)\s+([\w$]+)")
_FN = re.compile(r"\b(?:fn|func|fun)\b")
_TYPE = re.compile(r"\b(?:class|struct|impl|trait|interface|enum|object|record)\b")
_C_FUNC = re.compile(r"(?:^|[\n;{}])\s*(?:[\w:~<>,\*&\[\]\s]+?\s[\*&]*|[\*&]+)([\w~]+)\s*\(")
_NOT_NAME = frozenset({"if", "for", "while", "switch", "catch", "return", "sizeof", "new", "else", "do",
                       "foreach", "with", "when", "lock", "using", "match", "synchronized"})
_CALL = re.compile(r"([\w$]+)\s*(?:::<[^>]*>)?\s*\(")


def _after_params(code: str, popen: int) -> int:
    """Index after the ')' that closes the parameter list at popen, or -1."""
    from rco.lang.engine import match_paren
    close = match_paren(code, popen)
    return close + 1 if close > popen else -1


def _body_brace(code: str, i: int, arrow: bool = False) -> int:
    """The '{' that opens a body, scanning from i (after the parameter list) over a return type,
    a where clause or '=>'. A '{...}' type literal is skipped when another '{' follows it.
    -1 when a ';', '=' or '}' comes first (a declaration, a call or an expression body)."""
    n = len(code)
    while i < n:
        c = code[i]
        if c in " \t\r\n":
            i += 1
        elif code.startswith("=>", i):
            arrow = True
            i += 2
        elif c == "{":
            if not arrow:
                from rco.lang.engine import match_brace
                close = match_brace(code, i)
                j = close + 1
                while j < n and code[j] in " \t\r\n":
                    j += 1
                if 0 <= close and j < n and code[j] == "{":
                    return j  # a return type object literal, then the body
            return i
        elif c in ";}":
            return -1
        elif c == "=" and not code.startswith("=>", i) and code[i - 1] not in "=!<>":
            return -1
        elif arrow and c in "),":
            return -1  # an expression-bodied arrow
        else:
            i += 1
    return -1


def _brace_symbols(path: str, text: str) -> list[Sym] | None:
    from rco.lang.engine import match_brace, scan
    try:
        from rco.registry import lang_of
        s = scan(text, lang_of(path.split("!/")[-1]))  # the file's own lexer, looked up, not named
    except Exception:  # noqa: BLE001 - an odd file falls back to windows
        return None
    code = s.code
    lines = text.split("\n")
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln) + 1)
    line_of = lambda off: bisect_right(starts, off)  # noqa: E731
    found: dict[tuple[int, int], Sym] = {}

    def add(name: str, kind: str, head: int, brace: int) -> None:
        if brace < 0:
            return
        close = match_brace(code, brace)
        if close <= brace:
            return
        while head < len(code) and code[head] in "\n;{} \t\r":
            head += 1
        a, b = line_of(head), line_of(close)
        a = _above(lines, a)
        key = (a, b)
        if key in found and found[key].name:
            return
        body = code[brace:close]
        found[key] = Sym(name, kind, a, b, frozenset(_CALL.findall(body)) - _NOT_NAME)

    def type_brace(i: int) -> int:
        """The '{' of a class/struct/impl body after i, or -1 when a ';' ends the item first."""
        n = len(code)
        while i < n:
            if code[i] == "{":
                return i
            if code[i] in ";}":
                return -1
            i += 1
        return -1

        for m in _JS_FUNC.finditer(code):
            i = _after_params(code, m.end() - 1)
            if i > 0:
                add(m.group(1), "function", m.start(), _body_brace(code, i))
        for m in _JS_ARROW.finditer(code):
            add(m.group(1), "function", m.start(), _body_brace(code, m.end(), arrow=True))
        for m in _JS_METHOD.finditer(code):
            name = m.group(1)
            if name in _NOT_NAME:
                continue
            i = _after_params(code, m.end() - 1)
            if i > 0:
                add(name.lstrip("#"), "method", m.start(), _body_brace(code, i))
        for m in _JS_CLASS.finditer(code):
            add(m.group(1), "class", m.start(), type_brace(m.end()))
    for m in _FN.finditer(code):
        p = code.find("(", m.end())
        nxt = re.search(r"[{};=]", code[m.end():m.end() + 200])
        if p < 0 or (nxt and m.end() + nxt.start() < p):
            continue
        rest = code[m.end():m.end() + 200]
        recv = re.match(r"\s*\(", rest)
        name = ""
        if recv:  # a method with a receiver: func (s *T) Name(...)
            i = _after_params(code, m.end() + recv.end() - 1)
            nm = re.match(r"\s*([\w$]+)\s*(?:\[[^\]]*\]\s*)?\(", code[i:i + 200]) if i > 0 else None
            if nm:
                name = nm.group(1)
                p = code.find("(", i)
        else:
            nm = re.match(r"\s*([\w$]+)", rest)
            name = nm.group(1) if nm else ""
        i = _after_params(code, p)
        if i <= 0:
            continue
        add(name, "function", m.start(), _body_brace(code, i))
    for m in _C_FUNC.finditer(code):
        name = m.group(1)
        if name in _NOT_NAME:
            continue
        i = _after_params(code, m.end() - 1)
        if i > 0:
            add(name, "function", m.start(), _body_brace(code, i))
    for m in _TYPE.finditer(code):
        add("", "class", m.start(), type_brace(m.end()))
    return sorted(found.values(), key=lambda x: (x.start, -x.end))


def symbols_of(path: str, text: str) -> list[Sym] | None:
    """symbol spans of a code file, or None when no symbol reader fits.

    A file the Python parser accepts is read with ast. Any other file that has braces is read
    with the shared scanner of rco.lang.engine, whose lexer is picked by the registry from the
    path, so no language is named here."""
    py = python_symbols(text)
    if py is not None:
        return py  # a file the Python parser accepts
    from rco.registry import lang_of
    if lang_of(path.split("!/")[-1]) and "{" in text and "}" in text:
        return _brace_symbols(path, text)  # a code file; other files (YAML, JSON, Markdown) use windows
    return py


def header_end(path: str, text: str, symbols: Sequence[Sym] | None) -> int:
    """Last line of the leading comment, docstring and import block (0 when there is none)."""
    lines = text.split("\n")
    first_symbol = min((s.start for s in symbols or () if s.start > 1), default=len(lines) + 1)
    end = 0
    doc = ""
    for i, ln in enumerate(lines[:HEADER_LINES], 1):
        if i >= first_symbol and not doc:
            break
        t = ln.strip()
        if doc:
            end = i
            if doc in t:
                doc = ""
            continue
        if t[:3] in ('"""', "'''"):
            q = t[:3]
            if q not in t[3:]:
                doc = q
            end = i
            continue
        if (not t or t.startswith(("#", "//", "/*", "*", "import ", "from ", "use ", "using ", "package ",
                                   "require", "#!", "#include", "import(", "export {", "pub use"))
                or ("require(" in t and t.startswith(("const ", "var ", "let ")))):
            if t:
                end = i
            continue
        break
    return end


# ------------------------------------------------------------------ ranges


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


# ------------------------------------------------------------------ rco suspects --slice-mode


SLICE_MODES = ("files", "symbols")


def head_texts(repo, sha: str, paths: Iterable[str]) -> dict[str, str]:
    """path -> text of the given paths at sha, read through gitread (once per blob per run)."""
    from rco.ci.suspects import readable, text_of
    from rco.core import gitread
    from rco.core.sources import Sources
    want = set(paths)
    ents = [e for e in readable(gitread.ls_tree(repo, sha)) if e.path in want]
    src = Sources(repo, ents)
    src.fetch([e.path for e in ents])
    out = {}
    for e in ents:
        t = text_of(src[e.path])
        if t is not None:
            out[e.path] = t
    return out


class SliceReport:
    """A suspects report plus its slice: the report's own JSON keys and markdown, unchanged,
    then slice_mode, slice_ranges and slice (JSON) or a "## slice" section (markdown)."""

    def __init__(self, report, sl: Slice) -> None:
        self.report = report
        self.slice = sl

    def to_obj(self) -> dict:
        obj = self.report.to_obj()
        obj["slice_mode"] = self.slice.mode
        obj["slice_ranges"] = [{"path": p, "start": s, "end": e} for p, s, e in self.slice.ranges]
        obj["slice"] = self.slice.text
        return obj

    def to_markdown(self) -> str:
        md = self.report.to_markdown().rstrip("\n") + "\n"
        if not self.slice.ranges:
            return md + f"\n## slice ({self.slice.mode})\n\nno flagged file to slice\n"
        return md + f"\n## slice ({self.slice.mode})\n\n```\n{self.slice.text}```\n"

    def exit_code(self):
        return self.report.exit_code()


def with_slice(repo, report, mode: str) -> SliceReport:
    """The report with the slice of its listed findings' files, read at the report's head."""
    hits: dict[str, list[int]] = {}
    for f in report.findings:
        hits.setdefault(f.path, []).append(f.line)
    texts = head_texts(repo, report.head, hits) if hits and report.head else {}
    return SliceReport(report, slice_texts(texts, {p: h for p, h in hits.items() if p in texts}, mode))
