from __future__ import annotations

import ast
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

HEADER_LINES = 40


@dataclass(frozen=True, slots=True)
class Sym:
    name: str
    kind: str            # function, method, class, block
    start: int           # 1-based, inclusive (decorators and attributes above included)
    end: int
    calls: frozenset[str] = frozenset()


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
