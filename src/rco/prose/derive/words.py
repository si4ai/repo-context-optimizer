from __future__ import annotations

import re
from typing import Iterable, Mapping
from rco.core.forest_model import PROSE_CAP
from rco.core.model import CONTAINERS, Kind, Node, Tree
from rco.prose.mine import cap
from rco.registry import DOTTED, dotted_index, is_dotted, lang_of, nocase, package_of, pick

DERIVED_PROMPT_VERSION = "derived/1"


LIST_MAX = 4  # names per list before "+N more"


_FN_KINDS = (Kind.FUNCTION, Kind.METHOD)


_DOC_KINDS = (Kind.CLASS, Kind.FUNCTION, Kind.METHOD)


_KW = {"if", "for", "while", "switch", "catch", "return", "function", "typeof", "new", "await",
       "yield", "super", "this", "sizeof", "match", "loop", "fn", "func", "go", "defer", "select",
       "elif", "case", "do", "else", "in", "of", "delete", "void", "throw", "with", "not", "and",
       "or", "print", "len", "make", "append", "Some", "Ok", "Err", "None", "Box", "Vec", "String",
       "panic", "assert", "echo", "local", "export", "test", "set", "unset", "shift"}


def name_words(name: str) -> str:
    """`build_map` -> "Build map"; `getJobById` -> "Get job by id"; `Install-Tools` -> "Install tools"."""
    base = name.strip("_$#")
    parts = re.split(r"[_\-\s.]+", base)
    words: list[str] = []
    for p in parts:
        words += [w for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z0-9]+|[A-Z]", p) if w]
    if not words:
        return name
    out = [w if (w.isupper() and len(w) > 1) else w.lower() for w in words]
    out[0] = out[0][:1].upper() + out[0][1:]
    return " ".join(out)


def _split_top(s: str) -> list[str]:
    out, d, cur = [], 0, []
    for ch in s:
        if ch in "([{<":
            d += 1
        elif ch in ")]}>":
            d -= 1
        if ch == "," and d == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def params_and_return(sig: str) -> tuple[list[str], str]:
    """Parameter names and the return type text from a sig, best effort."""
    s = sig.strip()
    if s.startswith("<") or s.startswith("["):  # type parameters
        d = 0
        for i, ch in enumerate(s):
            d += ch in "<[" and 1 or (-1 if ch in ">]" else 0)
            if d == 0:
                s = s[i + 1:].lstrip()
                break
    if not s.startswith("("):
        return [], ""
    d, end = 0, len(s)
    for i, ch in enumerate(s):
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                end = i
                break
    names = []
    for p in _split_top(s[1:end]):
        p = re.sub(r"^\[[^\]]*\]\s*", "", p)  # PowerShell [type]$name
        m = re.match(r"[*&\s]*(?:mut\s+)?\$?([A-Za-z_][\w]*)", p)
        if not m:
            continue
        n = m.group(1)
        if n in ("self", "cls", "this", "mut") or p.strip() in ("*", "/"):
            continue
        names.append(n)
    rest = s[end + 1:].strip()
    rest = re.sub(r"\s+where\s.*$", "", rest)
    ret = ""
    if rest.startswith("->"):
        ret = rest[2:].strip()
    elif rest.startswith(":"):
        ret = rest[1:].strip()
    elif rest and not rest.startswith(("{", "=")):
        ret = rest  # Go: (args) T or (args) (T, error)
    if ret in ("None", "void", "()", "Unit"):
        ret = ""
    return names, ret


def _names(xs: Iterable[str], limit: int = LIST_MAX, keep_order: bool = False) -> str:
    xs = list(dict.fromkeys(xs)) if keep_order else sorted(set(xs))
    shown = ", ".join(xs[:limit])
    return shown + (f" (+{len(xs) - limit} more)" if len(xs) > limit else "")


def _counted(word: str, xs: Iterable[str]) -> str:
    xs = set(xs)
    return f"{word}{'' if len(xs) == 1 else 's'} {_names(xs, 3)}"


def symbol_doc(n: Node, calls: Iterable[str] = (), callers: Iterable[str] = ()) -> str:
    """One deterministic line for a symbol from its name, signature, calls and callers."""
    bits = [name_words(n.name) + "."]
    if n.kind in _FN_KINDS:
        params, ret = params_and_return(n.sig)
        if params:
            bits.append(f"Takes {_names(params, 6, keep_order=True)}.")
        if ret:
            bits.append(f"Returns {ret}.")
    elif n.kind is Kind.CLASS:
        kind = dict(n.attrs).get("kind", "class")
        members = [c.name for c in n.children if c.kind in _FN_KINDS]
        fields = [c.name for c in n.children if c.kind is Kind.FIELD]
        if n.sig and kind in ("class", "struct", "trait", "interface"):
            bases = re.sub(r"^[(<\[].*?[)>\]]\s*", "", n.sig) if n.sig[:1] in "<[" else n.sig
            if bases.strip("()"):
                bits.append(f"{kind.capitalize()} over {bases.strip('()')}.")
        if fields:
            bits.append(f"Fields {_names(fields)}.")
        if members:
            bits.append(f"Methods {_names(members)}.")
    calls = sorted(set(calls) - {n.name})
    if calls:
        bits.append(f"Calls {_names(calls)}.")
    callers = sorted(set(callers))
    if callers:
        bits.append(f"Called by {_names(callers, 3)}.")
    return cap(" ".join(bits), PROSE_CAP)


def module_prose(tree: Tree, commands: Iterable[str] = (), tables: Iterable[str] = (),
                 routes: Iterable[str] = ()) -> str:
    """One deterministic line for a module from what its Tree defines and owns; "" if empty."""
    classes, funcs, consts = set(), set(), set()
    langs: set[str] = set()

    def visit(n: Node) -> None:
        if n.kind in CONTAINERS:
            langs.add(dict(n.attrs).get("lang", DOTTED.name) if n.kind is Kind.SRCMODULE else DOTTED.name)
            for c in n.children:
                visit(c)
        elif n.kind is Kind.CLASS:
            classes.add(n.name)
        elif n.kind is Kind.FUNCTION:
            funcs.add(n.name)
        elif n.kind is Kind.CONSTANT:
            consts.add(n.name)

    for top in tree.nodes:
        visit(top)
    bits = []
    if classes:
        bits.append(_counted("type", classes))
    if funcs:
        bits.append(_counted("function", funcs))
    if not bits and consts:
        bits.append(_counted("constant", consts))
    owned = []
    for label, xs in (("command", commands), ("table", tables), ("route", routes)):
        xs = list(xs)
        if xs:
            owned.append(_counted(label, xs))
    if not bits and not owned:
        return ""
    lead = ("Defines " + "; ".join(bits) + ".") if bits else ""
    own = ("Owns " + "; ".join(owned) + ".") if owned else ""
    lang = f" ({', '.join(sorted(langs))})" if len(langs) > 1 else ""
    return cap((lead + lang + " " + own).strip(), PROSE_CAP)
