"""Deterministic source scanner for brace languages and shells (no LLM, no deps).

The shared engine of every rco.lang language: its extractor and its edge
rule read these masks, by the language id the rco.registry spec names.

Two masks of the same length as the text, newlines kept:
  nc:   comments blanked to spaces (strings kept), for signatures;
  code: comments and string bodies blanked, for structure (braces, keywords).
Comment spans are kept for doc lines. The scanner never raises on odd input:
an unclosed string or comment runs to the end of the text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

SIG_MAX = 240

# Kotlin (card 1364): own string rules, see _kt_string_end; nested block comments like Rust.
# PHP (card 1365): only the code between <?php and ?> is scanned; # comments (not #[ attributes),
# heredocs and nowdocs, and "..." strings with {$...} templates.
# Swift (card 1367): nested block comments; "..." and """...""" strings with \(...)
# interpolation, raw strings #"..."# (any number of #), backtick names; ' starts no string.
# brace languages with """ text blocks, single-line "string" and 'c' literals (card 1362);
# later brace languages join this set as their cards land.
_TRIPLE_LANGS = ("java", "csharp")

# JS: a "/" after one of these (or at the start) starts a regex literal.
_REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^") | {""}
_REGEX_KW = ("return", "typeof", "case", "do", "else", "in", "of", "new", "delete",
             "void", "throw", "yield", "await")


@dataclass(frozen=True, slots=True)
class Scan:
    text: str
    nc: str
    code: str
    comments: tuple[tuple[int, int], ...]
    depth: tuple[int, ...]  # brace depth before each char of code

    def depth_at(self, i: int) -> int:
        return self.depth[i] if i < len(self.depth) else (self.depth[-1] if self.depth else 0)


def _blank(chars: list[str], a: int, b: int) -> None:
    for k in range(a, b):
        if chars[k] != "\n":
            chars[k] = " "



def _line_comment_end(text: str, i: int, n: int, lang: str) -> int:
    """Index of the first newline after i, or of `?>` when that comes first in PHP."""
    j = text.find("\n", i)
    j = n if j < 0 else j
    if lang == "php":
        k = text.find("?>", i)
        if 0 <= k < j:
            return k
    return j

def scan(text: str, lang: str) -> Scan:
    """lang: "js", "go", "rust", "java", "kotlin", "csharp", "php", "swift" or "sh". A replay run caches it by text (rco.core.memo)."""
    from rco.core import memo
    return memo.cached("scan", (text, lang), lambda: _scan(text, lang))


def _scan(text: str, lang: str) -> Scan:
    n = len(text)
    nc = list(text)
    code = list(text)
    comments: list[tuple[int, int]] = []
    i = 0
    last = ""  # last significant code char or word, for JS regex detection
    in_php = lang != "php"  # a PHP file starts as text until its first <?php

    def prev_word(j: int) -> str:
        k = j
        while k > 0 and text[k - 1] in " \t\r\n":
            k -= 1
        e = k
        while k > 0 and (text[k - 1].isalnum() or text[k - 1] in "_$"):
            k -= 1
        return text[k:e]

    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if lang == "php":
            if not in_php:
                m = re.compile(r"<\?(?:php\b|=)").search(text, i)
                e = m.end() if m else n
                _blank(nc, i, e)
                _blank(code, i, e)
                i, in_php = e, True
                continue
            if c == "?" and nxt == ">":
                _blank(nc, i, i + 2)
                _blank(code, i, i + 2)
                i, in_php = i + 2, False
                continue
            if c == "#" and nxt != "[":
                j = _line_comment_end(text, i, n, "php")
                comments.append((i, j))
                _blank(nc, i, j)
                _blank(code, i, j)
                i = j
                continue
            hm = re.compile(r"<<<[ \t]*(['\"]?)([A-Za-z_]\w*)\1[ \t]*\r?\n").match(text, i) if c == "<" else None
            if hm:  # heredoc / nowdoc: the body is not code
                close = re.compile(r"^[ \t]*" + hm.group(2) + r"\b", re.M).search(text, hm.end())
                e = close.start() if close else n
                _blank(code, hm.end(), e)
                i = close.end() if close else n
                last = '"'
                continue
            if c in '"`':
                end = _php_string_end(text, i)
                _blank(code, i + 1, max(i + 1, end - 1))
                i = end
                last = '"'
                continue
        # comments
        if lang == "sh" and c == "#" and (i == 0 or text[i - 1] in " \t\n;|&(") \
                and not (i > 0 and text[i - 1] == "$"):
            j = text.find("\n", i)
            j = n if j < 0 else j
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if lang == "csharp" and c == "#" and not text[text.rfind("\n", 0, i) + 1:i].strip():
            j = text.find("\n", i)  # a preprocessor line (#if, #region): no code, no doc
            j = n if j < 0 else j
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if lang != "sh" and c == "/" and nxt == "/":
            j = _line_comment_end(text, i, n, lang)
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if lang != "sh" and c == "/" and nxt == "*":
            if lang in ("rust", "kotlin", "swift"):  # nested block comments
                d, j = 1, i + 2
                while j < n and d:
                    if text.startswith("/*", j):
                        d, j = d + 1, j + 2
                    elif text.startswith("*/", j):
                        d, j = d - 1, j + 2
                    else:
                        j += 1
            else:
                j = text.find("*/", i + 2)
                j = n if j < 0 else j + 2
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        # strings
        q = ""
        if lang == "kotlin" and c == '"':  # "..." and """...""" with ${...} templates
            end = _kt_string_end(text, i)
            body = 3 if text.startswith('"""', i) else 1
            _blank(code, i + body, max(i + body, end - body))
            i = end
            last = '"'
            continue
        if lang == "swift" and (c == '"' or (c == "#" and _SWIFT_RAW.match(text, i))):
            end, a, b = _swift_string_end(text, i)
            _blank(code, i + a, max(i + a, end - b))
            i = end
            last = '"'
            continue
        if lang in ("kotlin", "swift") and c == "`":  # `a name`: no braces from it, still an identifier
            j = text.find("`", i + 1)
            j = n if j < 0 or "\n" in text[i:j] else j
            for k in range(i + 1, j):
                code[k] = "_" if code[k] != "\n" else "\n"
            i = min(j + 1, n)
            last = "_"
            continue
        if lang == "csharp" and text.startswith('"""', i):  # raw string: 3 or more quotes, no escapes
            k = 3
            while text.startswith('"', i + k):
                k += 1
            e = text.find('"' * k, i + k)
            e = n if e < 0 else e
            _blank(code, i + k, e)
            i = min(e + k, n)
            last = '"'
            continue
        if lang in _TRIPLE_LANGS and text.startswith('"""', i):  # text block: no escapes end it
            j, e = i + 3, n
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text.startswith('"""', j):
                    e = j
                    break
                j += 1
            _blank(code, i + 3, min(e, n))
            i = min(e + 3, n)
            last = '"'
            continue
        if lang == "csharp" and c == '"' and i > 0 and (text[i - 1] == "@" or text[i - 2:i] == "@$"):
            # verbatim ($@"..." or @$"..."): "" is a quote
            j = i + 1
            while j < n:
                if text[j] == '"':
                    if text[j + 1:j + 2] == '"':
                        j += 2
                        continue
                    break
                j += 1
            _blank(code, i + 1, min(j, n))
            i = min(j, n) + 1
            last = '"'
            continue
        if c in "\"'`":
            q = c
            if lang in _TRIPLE_LANGS and c == "`":
                q = ""
            if lang == "rust" and c == "'":
                # char literal 'x' or '\n'; otherwise a lifetime
                if not (nxt == "\\" or (i + 2 < n and text[i + 2] == "'")):
                    q = ""
            if lang == "go" and c == "'":
                q = "'"
            if lang == "swift" and c == "'":
                q = ""
            if lang == "rust" and c == "`":
                q = ""
        if lang == "rust" and c == "r" and (nxt == '"' or nxt == "#") \
                and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")):
            m = re.match(r'r(#*)"', text[i:])
            if m:
                close = '"' + m.group(1)
                j = text.find(close, i + len(m.group(0)))
                j = n if j < 0 else j + len(close)
                _blank(code, i + len(m.group(0)), max(i + len(m.group(0)), j - len(close)))
                i = j
                last = '"'
                continue
        if lang == "js" and c == "/" and nxt not in "/*":
            pw = prev_word(i)
            k = i
            while k > 0 and text[k - 1] in " \t\r\n":
                k -= 1
            pc = text[k - 1] if k > 0 else ""
            if (pw in _REGEX_KW) or (not pw and pc in _REGEX_PREV):
                j, cls = i + 1, False
                while j < n and text[j] != "\n":
                    ch = text[j]
                    if ch == "\\":
                        j += 2
                        continue
                    if ch == "[":
                        cls = True
                    elif ch == "]":
                        cls = False
                    elif ch == "/" and not cls:
                        break
                    j += 1
                if j < n and text[j] == "/":
                    _blank(code, i + 1, j)
                    i = j + 1
                    last = "/"
                    continue
        if q == "`" and lang == "js":
            end = _skip_template(text, i)
            _blank(code, i + 1, end)
            i = end + 1
            last = q
            continue
        if q:
            j = i + 1
            raw = (lang == "go" and q == "`") or (lang == "sh" and q == "'")
            while j < n:
                ch = text[j]
                if ch == "\\" and not raw:
                    j += 2
                    continue
                if ch == q:
                    break
                if ch == "\n" and q in "\"'" and lang in ("js", "go", "kotlin") + tuple(_TRIPLE_LANGS):
                    break  # unterminated single-line string
                j += 1
            end = min(j, n)
            _blank(code, i + 1, end)
            i = end + 1
            last = q
            continue
        if not c.isspace():
            last = c
        i += 1
    del last
    depth: list[int] = []
    d = 0
    for ch in code:
        depth.append(d)
        if ch == "{":
            d += 1
        elif ch == "}":
            d = max(0, d - 1)
    return Scan(text, "".join(nc), "".join(code), tuple(comments), tuple(depth))


def _kt_string_end(text: str, i: int) -> int:
    """Index after the Kotlin string that opens at i; `${...}` may hold quotes and braces."""
    n = len(text)
    raw = text.startswith('"""', i)
    j = i + (3 if raw else 1)
    while j < n:
        ch = text[j]
        if raw:
            if text.startswith('"""', j):
                while j + 3 < n and text[j + 3] == '"':  # the last three quotes close it
                    j += 1
                return j + 3
        elif ch == "\\":
            j += 2
            continue
        elif ch == '"':
            return j + 1
        elif ch == "\n":
            return j
        if ch == "$" and text.startswith("${", j):
            j = _kt_skip_template(text, j + 2)
            continue
        j += 1
    return n


def _kt_skip_template(text: str, j: int) -> int:
    """Index after the `}` that closes a `${` template whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d == 0:
                return j + 1
        elif ch == '"':
            j = _kt_string_end(text, j)
            continue
        elif ch == "'":
            k = text.find("'", j + 2)
            j = k + 1 if 0 <= k <= j + 5 else j + 1
            continue
        j += 1
    return n


_SWIFT_RAW = re.compile(r'#+"')


def _swift_string_end(text: str, i: int) -> tuple[int, int, int]:
    """(index after, opening length, closing length) of the Swift string that opens at i.

    `#"..."#` is raw: only `\\#` escapes, and `\\#(...)` interpolates; the number of
    # signs must match. `\\(...)` may hold strings and parentheses. A one-line
    string that meets a newline ends there (closing length 0)."""
    n = len(text)
    k = 0
    while i + k < n and text[i + k] == "#":
        k += 1
    triple = text.startswith('"""', i + k)
    opening = k + (3 if triple else 1)
    close = ('"""' if triple else '"') + "#" * k
    esc = "\\" + "#" * k
    j = i + opening
    while j < n:
        if text.startswith(esc, j):
            j += len(esc)
            if j < n and text[j] == "(":
                j = _swift_interp_end(text, j + 1)
            else:
                j += 1
            continue
        if text.startswith(close, j):
            return j + len(close), opening, len(close)
        if not triple and text[j] == "\n":
            return j, opening, 0
        j += 1
    return n, opening, 0


def _swift_interp_end(text: str, j: int) -> int:
    """Index after the `)` that closes a Swift `\\(` interpolation whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                return j + 1
        elif ch == '"' or (ch == "#" and _SWIFT_RAW.match(text, j)):
            j = _swift_string_end(text, j)[0]
            continue
        j += 1
    return n


def _php_string_end(text: str, i: int) -> int:
    """Index after the PHP "..." or `...` string that opens at i; `{$...}` may hold quotes."""
    q, j, n = text[i], i + 1, len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == q:
            return j + 1
        if ch == "{" and text.startswith("{$", j):
            d, j = 1, j + 1
            while j < n and d:
                if text[j] == "{":
                    d += 1
                elif text[j] == "}":
                    d -= 1
                elif text[j] in "\"'":
                    k = j + 1
                    while k < n and text[k] != text[j]:
                        k += 2 if text[k] == "\\" else 1
                    j = k
                j += 1
            continue
        j += 1
    return n


def _skip_string(text: str, i: int) -> int:
    """Index of the closing quote of the JS string at i (or of the newline that ends it)."""
    q, j, n = text[i], i + 1, len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == q or ch == "\n":
            return j
        j += 1
    return n


def _skip_template(text: str, i: int) -> int:
    """Index of the backtick that closes the JS template literal at i.

    ${ ... } expressions are followed with their own strings, comments and
    nested templates, so a backtick inside an expression does not end it.
    Iterative, so deep nesting cannot overflow the stack.
    """
    n = len(text)
    stack = ["t"]  # "t" = in template text; an int = brace depth in an expression
    j = i + 1
    while j < n:
        ch = text[j]
        top = stack[-1]
        if top == "t":
            if ch == "\\":
                j += 2
                continue
            if ch == "`":
                stack.pop()
                if not stack:
                    return j
                j += 1
                continue
            if ch == "$" and j + 1 < n and text[j + 1] == "{":
                stack.append(0)
                j += 2
                continue
            j += 1
            continue
        if ch in "\"'":
            j = _skip_string(text, j) + 1
            continue
        if ch == "/" and j + 1 < n and text[j + 1] == "/":
            k = text.find("\n", j)
            j = n if k < 0 else k
            continue
        if ch == "/" and j + 1 < n and text[j + 1] == "*":
            k = text.find("*/", j + 2)
            j = n if k < 0 else k + 2
            continue
        if ch == "`":
            stack.append("t")
        elif ch == "{":
            stack[-1] = top + 1
        elif ch == "}":
            if top == 0:
                stack.pop()
            else:
                stack[-1] = top - 1
        j += 1
    return n


def match_brace(code: str, i: int) -> int:
    """Index of the } that closes the { at i, or len(code)."""
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d == 0:
                return j
    return len(code)


def find_open(code: str, i: int, stops: str = ";") -> int:
    """First { at paren/bracket depth 0 from i, or -1 if a stop char comes first."""
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch in "([":
            d += 1
        elif ch in ")]":
            d -= 1
        elif d <= 0:
            if ch == "{":
                return j
            if ch in stops:
                return -1
            if ch == "=" and j + 1 < len(code) and code[j + 1] == ">" and "=" in stops:
                return -1
    return -1


def match_paren(code: str, i: int, open_ch: str = "(", close_ch: str = ")") -> int:
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch == open_ch:
            d += 1
        elif ch == close_ch:
            d -= 1
            if d == 0:
                return j
    return len(code)


def norm(s: str, limit: int = SIG_MAX) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"([(\[<])\s+", r"\1", s)
    s = re.sub(r"\s+([)\]>,])", r"\1", s)
    if len(s) > limit:
        s = s[: limit - 3].rstrip() + "..."
    return s


_DOC_STRIP = re.compile(r"^\s*(?:/\*\*?|\*/|\*|///?|//!|#+|<#|#>)?\s?")


def comment_line(text: str) -> str:
    """First non-empty content line of a comment, markers stripped."""
    body = text
    if body.endswith("*/"):
        body = body[:-2]
    if body.endswith("#>"):
        body = body[:-2]
    for raw in body.splitlines():
        line = _DOC_STRIP.sub("", raw, count=1).strip()
        line = line.lstrip("!*/ ").strip()
        if line and not set(line) <= set("-=*#~_/"):
            return line
    return ""


def doc_before(s: Scan, start: int) -> str:
    """Doc line from the comment block that ends right before start (blank space only between)."""
    block: list[tuple[int, int]] = []
    pos = start
    for a, b in reversed(s.comments):
        if b > pos:
            continue
        gap = s.text[b:pos]
        if gap.strip() or gap.count("\n") > 1:
            break
        block.append((a, b))
        pos = a
        # a comment that starts mid-line (trailing comment) ends the block
        ls = s.text.rfind("\n", 0, a) + 1
        if s.text[ls:a].strip():
            break
    if not block:
        return ""
    block.reverse()
    return comment_line("\n".join(s.text[a:b] for a, b in block))


def header_doc(s: Scan) -> str:
    """Doc line of the first comment, when it comes before any code (shebang skipped)."""
    if not s.comments:
        return ""
    a, b = s.comments[0]
    before = s.code[:a]
    if s.text.startswith("#!"):
        before = s.code[s.text.find("\n") + 1:a] if "\n" in s.text else ""
    if before.strip():
        return ""
    if s.text[a:b].startswith("#!"):
        if len(s.comments) < 2:
            return ""
        a, b = s.comments[1]
        if s.code[s.text.find("\n") + 1:a].strip():
            return ""
    return comment_line(s.text[a:b])


def line_starts(s: Scan, lo: int, hi: int, depth: int):
    """Offsets (after indentation) of lines in [lo, hi) that start at brace depth `depth`."""
    i = lo
    while i < hi:
        j = s.code.find("\n", i, hi)
        j = hi if j < 0 else j
        k = i
        while k < j and s.code[k] in " \t\r":
            k += 1
        if k < j and s.depth_at(k) == depth:
            yield k
        i = j + 1
