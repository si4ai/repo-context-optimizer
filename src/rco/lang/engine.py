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
# CSS (card 1369): /* */ comments only (`//` is text, as in url(http://...)); strings end at a newline.
# Ruby (card 1366): _scan_ruby, its own masks and `end`-keyword depth (see there).
# C and C++ (card 1368): ' is a char literal, ` is no quote, a "..." string ends at a newline,
# and a C++ raw string R"delim(...)delim" has no escapes.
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
    """lang: "js", "go", "rust", "java", "kotlin", "csharp", "php", "css", "ruby", "swift", "c" or "sh".

    A replay run caches it by text (rco.core.memo). Ruby has its own masks and
    keyword depth (_scan_ruby); every other language shares _scan.
    """
    from rco.core import memo
    if lang == "ruby":
        return memo.cached("scan", (text, lang), lambda: _scan_ruby(text))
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
        if lang == "sh" and c == "\\" and i + 1 < n and text[i + 1] != "\n":
            i += 2  # outside quotes a backslash escapes the next character: `\'` opens no string
            last = "x"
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
        if lang not in ("sh", "css") and c == "/" and nxt == "/":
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
            if lang in ("rust", "css", "c") and c == "`":
                q = ""
        if lang == "c" and c == '"' and i > 0 and text[i - 1] == "R" \
                and (i < 2 or not (text[i - 2].isalnum() or text[i - 2] == "_") or text[i - 2] in "uUL8"):
            m = re.compile(r'"([^()\\\s"]{0,16})\(').match(text, i)
            if m:
                close = ")" + m.group(1) + '"'
                j = text.find(close, m.end())
                j = n if j < 0 else j + len(close)
                _blank(code, m.end(), max(m.end(), j - len(close)))
                i = j
                last = '"'
                continue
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
        if q == '"' and lang == "sh":
            end = _sh_dq_end(text, i + 1)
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
                if ch == "\n" and q in "\"'" and lang in ("js", "go", "kotlin", "css", "c") + tuple(_TRIPLE_LANGS):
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


def _sh_dq_end(text: str, j: int) -> int:
    """Index of the `"` that closes the shell string whose body starts at j.

    A `$( ... )` inside the string is a command with its own quotes: `"$(a "$b" 'c')"` is one
    string, so the quotes inside the substitution do not close it (card 1423, nvm.sh).
    """
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == '"':
            return j
        if ch == "$" and text.startswith("$(", j):
            j = _sh_subst_end(text, j + 2) + 1
            continue
        j += 1
    return n


def _sh_subst_end(text: str, j: int) -> int:
    """Index of the `)` that closes a `$(` whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "'":
            k = text.find("'", j + 1)
            j = (n - 1 if k < 0 else k) + 1
            continue
        if ch == '"':
            j = _sh_dq_end(text, j + 1) + 1
            continue
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                return j
        j += 1
    return n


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


# --- Ruby (card 1366) ---------------------------------------------------------------------
# Ruby blocks close with `end`, not `}`, and its literals are irregular, so it has its own
# pass. Masks: `#` and =begin/=end comments; '...', "...", `...` with #{...} inside;
# %q %Q %w %W %i %I %r %s %x and bare % literals with nesting delimiters; /regex/ where an
# operand is expected; heredocs (<<~ID, <<-ID, <<ID, quoted ids), whose bodies start on the
# next line; ?x character literals; $' and other punctuation globals; text after __END__.
# A masked literal keeps its first and last character (a `"` for % literals), so a word
# before a modifier `if` still ends in a value. Depth counts the keyword blocks only
# (ruby_blocks): it rises after class, module, def (not an endless def), do, begin, case,
# for and a statement-start if/unless/while/until, and falls after `end`.

_RB_EXPR_WORDS = frozenset((
    "if", "unless", "while", "until", "and", "or", "not", "return", "when", "in", "case",
    "else", "elsif", "then", "do", "begin", "yield", "puts", "print", "raise", "break", "next"))
_RB_HEREDOC = re.compile(r"<<([~-]?)([\"'`]?)([A-Za-z_]\w*)\2")
_RB_PCT = re.compile(r"%([qQwWiIrsx]?)([^\w\s])")
_RB_PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">"}
_RB_OP_SYM = re.compile(r":(?:\[\]=?|\*\*|<=>|===?|=~|!=|!~|<<|>>|<=|>=|[+\-*/%<>!~^&|])")
_RB_GVAR_PUNCT = set("'\"`/#;:,.<>!?@&~=*$\\0_")


def _rb_quoted_end(text: str, i: int, close: str, opener: str = "", interp: bool = True) -> int:
    """Index after the literal whose body starts at i and ends at close (nesting opener)."""
    n, d, j = len(text), 0, i
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if interp and ch == "#" and j + 1 < n and text[j + 1] == "{":
            j = _rb_interp_end(text, j + 2)
            continue
        if opener and ch == opener:
            d += 1
        elif ch == close:
            if d == 0:
                return j + 1
            d -= 1
        j += 1
    return n


def _rb_prev_char(text: str, j: int) -> str:
    """The last non-blank character before j, or ""."""
    k = j - 1
    while k >= 0 and text[k] in " \t\r\n":
        k -= 1
    return text[k] if k >= 0 else ""


def _rb_interp_end(text: str, j: int) -> int:
    """Index after the } that closes a #{ whose code starts at j (strings inside skipped)."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch in "\"`":
            j = _rb_quoted_end(text, j + 1, ch)
            continue
        if ch == "'":
            j = _rb_quoted_end(text, j + 1, "'", interp=False)
            continue
        if ch == "/" and _rb_prev_char(text, j) in ("", "(", ",", "=", "|", "&", "!", "{", "["):
            j = _rb_quoted_end(text, j + 1, "/")  # a regex literal in the interpolated code
            continue
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d == 0:
                return j + 1
        j += 1
    return n


def _scan_ruby(text: str) -> Scan:
    n = len(text)
    nc = list(text)
    code = list(text)
    comments: list[tuple[int, int]] = []
    heredocs: list[tuple[bool, str]] = []  # (indented terminator, id) waiting for the next line
    i = 0
    last = ""  # last significant token: a word, or one punctuation char ('"' after a literal)

    def value_before() -> bool:
        if not last:
            return False
        if last[0].isalnum() or last[0] in "_@$":
            return last not in _RB_EXPR_WORDS
        return last in ")]}\"'"

    def mask(a: int, b: int, keep_ends: bool = True, both: bool = False) -> None:
        """Blank the literal [a, b) in code (and nc when both); keep its first and last char."""
        lo, hi = (a + 1, b - 1) if keep_ends else (a, b)
        _blank(code, lo, max(lo, hi))
        if both:
            _blank(nc, lo, max(lo, hi))

    while i < n:
        c = text[i]
        if i == 0 or text[i - 1] == "\n":
            if text.startswith("=begin", i) and (i + 6 >= n or text[i + 6] in " \t\r\n"):
                m = re.compile(r"^=end\b.*$", re.M).search(text, i + 6)
                e = m.end() if m else n
                comments.append((i, e))
                _blank(nc, i, e)
                _blank(code, i, e)
                i = e
                continue
            if re.compile(r"__END__\r?$", re.M).match(text, i):
                _blank(code, i, n)
                _blank(nc, i, n)
                break
        if c == "\n" and heredocs:
            p = i + 1  # the bodies start on the next line, one after the other
            for indented, ident in heredocs:
                body = p
                while p < n:
                    e = text.find("\n", p)
                    e = n if e < 0 else e
                    line = text[p:e].rstrip("\r")
                    p = e + 1
                    if (line.strip() if indented else line) == ident:
                        _blank(code, body, e)
                        break
                else:
                    _blank(code, body, n)
            heredocs = []
            i, last = min(p, n), ""
            continue
        if c == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            comments.append((i, j))
            _blank(nc, i, j)
            _blank(code, i, j)
            i = j
            continue
        if c in "\"`":
            e = _rb_quoted_end(text, i + 1, c)
            mask(i, e)
            i, last = e, '"'
            continue
        if c == "'":
            e = _rb_quoted_end(text, i + 1, "'", interp=False)
            mask(i, e)
            i, last = e, '"'
            continue
        if c == ":" and i + 1 < n and text[i + 1] in "\"'" and not (i > 0 and text[i - 1] == ":"):
            q = text[i + 1]
            e = _rb_quoted_end(text, i + 2, q, interp=q == '"')
            mask(i + 1, e)
            i, last = e, '"'
            continue
        if c == ":" and not (i > 0 and text[i - 1] == ":"):
            m = _RB_OP_SYM.match(text, i)
            if m and text[m.end():m.end() + 1] != ":":
                i, last = m.end(), '"'  # an operator symbol: :/, :**, :[]=
                continue
        if c == "$" and i + 1 < n and text[i + 1] in _RB_GVAR_PUNCT:
            i += 2
            last = "$"
            continue
        if c == "?" and not value_before() and i + 1 < n and not text[i + 1].isspace():
            k = i + 2 if text[i + 1] != "\\" else i + 3
            if k >= n or not (text[k].isalnum() or text[k] == "_"):
                _blank(code, i + 1, min(k, n))
                i, last = min(k, n), '"'
                continue
        if c == "<" and text.startswith("<<", i):
            m = _RB_HEREDOC.match(text, i)
            if m and (m.group(1) or m.group(2) or (m.group(3)[0].isupper() and m.group(3).upper() == m.group(3))):
                if m.group(1) or not value_before() or text[i - 1:i] in " \t(,":
                    heredocs.append((bool(m.group(1)), m.group(3)))
                    i, last = m.end(), '"'
                    continue
        if c == "%":
            m = _RB_PCT.match(text, i)
            if m and m.group(2) != "=" and (not value_before() or (
                    i > 0 and text[i - 1] in " \t" and (m.group(1) or m.group(2) in "([{<|!/^"))):
                kind, o = m.group(1), m.group(2)
                close = _RB_PAIRS.get(o, o)
                e = _rb_quoted_end(text, m.end(), close, o if o in _RB_PAIRS else "",
                                   interp=kind in ("", "Q", "W", "I", "r", "x"))
                _blank(code, i, e)
                code[i] = '"'
                if e - 1 > i:
                    code[e - 1] = '"'
                i, last = e, '"'
                continue
        if c == "/":
            regex = not value_before() or (
                last and (last[0].isalpha() or last[0] == "_") and i > 0 and text[i - 1] in " \t"
                and i + 1 < n and text[i + 1] not in " \t=")
            if regex:
                e = _rb_quoted_end(text, i + 1, "/")
                while e < n and text[e] in "imxounse":
                    e += 1
                _blank(code, i, e)
                code[i] = code[e - 1] = '"'
                i, last = e, '"'
                continue
        if c.isalpha() or c == "_" or c in "@" or (c == "$" and i + 1 < n):
            m = re.compile(r"[@$]{0,2}[A-Za-z_\w]*[\w]").match(text, i) or re.compile(r".").match(text, i)
            e = m.end()
            if e < n and text[e] in "?!" and not (e + 1 < n and text[e + 1] in "=~") \
                    and not text[i].isupper():
                e += 1
            last = text[i:e]
            i = e
            continue
        if c.isdigit():
            m = re.compile(r"\d[\w]*(?:\.\d[\w]*)?").match(text, i)
            i, last = m.end(), "0"
            continue
        if not c.isspace():
            last = c
        elif c == "\n":
            last = "\n" if last not in ("\\",) else last
        i += 1
    code_s = "".join(code)
    depth = [0] * len(code_s)
    d = 0
    events: dict[int, int] = {}
    for b in ruby_blocks(code_s):
        events[b[2]] = events.get(b[2], 0) + 1
        events[b[4]] = events.get(b[4], 0) - 1
    for k in range(len(code_s)):
        d += events.get(k, 0)
        depth[k] = max(0, d)
    return Scan(text, "".join(nc), code_s, tuple(comments), tuple(depth))


_RB_KW = re.compile(r"(?<![\w@$])(class|module|def|if|unless|while|until|case|begin|for|do|end)(?![\w?!])")
_RB_OPS = r"\[\]=?|<=>|===?|=~|!=|!~|\+@|-@|\*\*|<<|>>|<=|>=|[+\-*/%<>~^&|!]"
_RB_DEF = re.compile(rf"def\s+(?:(?:self|[A-Za-z_]\w*)\s*\.\s*)?(?:[A-Za-z_]\w*[?!=]?|{_RB_OPS})")


_RB_OPENER_AFTER = frozenset(("then", "else", "do", "begin", "and", "or", "not", "in", "when"))


def _rb_statement_start(code: str, k: int) -> bool:
    """True when the keyword at k starts an expression (not a trailing modifier)."""
    j = k - 1
    while j >= 0 and code[j] in " \t\r":
        j -= 1
    if j < 0 or code[j] in "\n;=(,[{|&+-*/%<>~^":
        return True
    if code[j] in "?!:":  # empty? if x, save! if x; a label (key: if x) or a ternary's : start one
        return code[j] == ":"
    if code[j].isalnum() or code[j] == "_":
        e = j + 1
        while j >= 0 and (code[j].isalnum() or code[j] == "_"):
            j -= 1
        return code[j + 1:e] in _RB_OPENER_AFTER and code[j:j + 1] != "."
    return False


def _rb_endless_def(code: str, at: int) -> bool:
    """def at `at` is `def name(args) = expr` or `def name = expr`: no `end` follows."""
    m = _RB_DEF.match(code, at)
    if not m:
        return False
    j = m.end()
    while j < len(code) and code[j] in " \t":
        j += 1
    if j < len(code) and code[j] == "(":
        j = match_paren(code, j) + 1
        while j < len(code) and code[j] in " \t":
            j += 1
    return j < len(code) and code[j] == "=" and code[j + 1:j + 2] not in ("=", "~", ">")


def ruby_blocks(code: str) -> tuple[tuple[str, int, int, int, int], ...]:
    """Keyword blocks of a Ruby code mask: (keyword, start, after keyword, end start, after end).

    Sorted by start. A block with no `end` (unbalanced input) ends at len(code).
    """
    from rco.core import memo
    return memo.cached("ruby_blocks", code, lambda: _ruby_blocks(code))


def _ruby_blocks(code: str) -> tuple[tuple[str, int, int, int, int], ...]:
    out: list[tuple[str, int, int, int, int]] = []
    stack: list[tuple[str, int, int]] = []
    loop_line = -1  # a while/until/for header is open until this newline: its `do` adds no block
    for m in _RB_KW.finditer(code):
        kw, k = m.group(1), m.start()
        if k > 0 and code[k - 1] in ".:" and code[k - 2:k] != "..":
            continue  # a method call or a symbol: x.class, x&.end, :end, A::end
        e = m.end()
        if e < len(code) and code[e] == ":" and code[e + 1:e + 2] != ":":
            continue  # a label: if: :x
        if re.search(r"\bdef\s+(?:self\s*\.\s*)?$", code[max(0, k - 24):k]):
            continue  # a method named like a keyword: def end
        if loop_line >= 0 and k > loop_line:
            loop_line = -1
        if kw == "end":
            if stack:
                okw, ok, oe = stack.pop()
                out.append((okw, ok, oe, k, e))
            continue
        if kw == "do":
            if loop_line >= 0:
                loop_line = -1
                continue
            stack.append((kw, k, e))
            continue
        if kw in ("if", "unless", "while", "until", "for") and not _rb_statement_start(code, k):
            continue
        if kw == "def" and _rb_endless_def(code, k):
            continue
        if kw in ("while", "until", "for"):
            nl = code.find("\n", e)
            semi = code.find(";", e)
            ends = [x for x in (nl, semi) if x >= 0]
            loop_line = min(ends) if ends else len(code)
        stack.append((kw, k, e))
    for kw, k, e in reversed(stack):
        out.append((kw, k, e, len(code), len(code)))
    return tuple(sorted(out, key=lambda b: (b[1], -b[4])))
