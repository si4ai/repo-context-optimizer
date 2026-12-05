"""Ruby's scanner (card 1366), run by rco.lang.engine: its own masks and keyword depth."""
from __future__ import annotations

import re

from rco.lang.lexkit import Lexer, blank as _blank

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


def _scan_ruby(text: str) -> tuple:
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
    return text, "".join(nc), code_s, tuple(comments), tuple(depth)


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
        from rco.lang.engine import match_paren  # engine imports this module first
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


LEXER = Lexer("ruby", whole=_scan_ruby)
