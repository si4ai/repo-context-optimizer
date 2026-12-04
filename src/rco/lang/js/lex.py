"""JavaScript and TypeScript scanner rules, run by rco.lang.engine.

A "/" after an operator, an opening bracket, a keyword in _REGEX_KW or at the start
starts a regex literal; `...` template literals hold ${ ... } code with its own
strings, comments and templates; "..." and '...' end at a newline.
"""
from __future__ import annotations

from rco.lang.lexkit import Ctx, Lexer, blank

# JS: a "/" after one of these (or at the start) starts a regex literal.
_REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^") | {""}
_REGEX_KW = ("return", "typeof", "case", "do", "else", "in", "of", "new", "delete",
             "void", "throw", "yield", "await")


def _prev_word(text: str, j: int) -> str:
    k = j
    while k > 0 and text[k - 1] in " \t\r\n":
        k -= 1
    e = k
    while k > 0 and (text[k - 1].isalnum() or text[k - 1] in "_$"):
        k -= 1
    return text[k:e]


def _strings(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    c = text[i]
    nxt = text[i + 1] if i + 1 < n else ""
    if c == "/" and nxt not in "/*":
        pw = _prev_word(text, i)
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
                blank(cx.code, i + 1, j)
                return j + 1
        return -1
    if c == "`":
        end = _skip_template(text, i)
        blank(cx.code, i + 1, end)
        return end + 1
    return -1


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


LEXER = Lexer("js", strings=_strings, string_chars="/`", one_line=True)
