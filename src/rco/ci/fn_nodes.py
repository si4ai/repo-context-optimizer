"""Function-level test selection for the languages whose registry rule lists test functions.

rco.lang.testfns gives each language's functions as spans (a name, where it starts and ends, and
whether it is a test or a fixture hook). A changed function is a changed name: one whose text
differs between BASE and HEAD, counting a function that is added or gone. A changed name spreads
through the unchanged functions of the files that import the change (one function at a time, to a
fixpoint). A test function is selected as `path::name` when its body, or the annotations above it,
names a changed name, or when the test itself changed. Comments are not names.

A test file runs whole, with the reason, when the file does not parse, has no test function, no
test function names a change, a fixture hook in it changed, or it changed outside its functions
(a field, a base class, a using or import line aside). A source file that changed outside its
functions (a constant, a field, an annotation) makes every test file of its language that its change
reaches run whole.
"""
from __future__ import annotations

import re
from typing import Mapping, NamedTuple, Sequence

from rco.core import memo, textio
from rco.lang.engine import scan
from rco.lang.testfns import FN, HOOK, TEST, Span
from rco.registry import lang_of, pick

WHOLE = "*"  # a change no name carries; in a source file's set it is followed by its language
_IDENT = re.compile(r"[A-Za-z_]\w*")
_SPACE = re.compile(r"\s+")
# a line that only names another file or namespace: a change there is not a change outside a function
_LINKS = re.compile(r"(?m)^[ \t]*(?:import|using|package|use|require|require_relative|require_once|"
                    r"include|include_once|#include|#import|namespace)\b[^\n{]*$")
_ROUNDS = 6


class _Index(NamedTuple):
    bodies: Mapping[str, str]  # name -> its functions' text, normalized
    hooks: frozenset[str]
    tests: tuple[tuple[str, frozenset[str]], ...]  # (name, names it uses), each test function
    skeleton: str  # the file with its outermost functions cut out
    helpers: tuple[tuple[str, frozenset[str]], ...]  # (name, names it uses), each function that is not a test
    unsure: bool = False  # the file may reach a function without naming it (dynamic dispatch)


def _rule(path: str):
    lang = lang_of(path)
    return pick(lang) if lang else None


def is_fn_file(path: str) -> bool:
    spec = _rule(path)
    return spec is not None and spec.test_fns is not None


def is_fn_test(path: str) -> bool:
    spec = _rule(path)
    return spec is not None and spec.test_fns is not None and spec.is_test(path.split("/"))


def _names(text: str) -> frozenset[str]:
    return frozenset(_IDENT.findall(text))


def _compute(lang: str, text: str) -> _Index | None:
    spec = pick(lang)
    try:
        s = scan(text, lang)
        spans: list[Span] = sorted(spec.test_fns.spans(s), key=lambda x: (x.start, -x.end))
    except Exception:  # noqa: BLE001
        return None
    names_code = s.code if spec.test_fns.names_code is None else spec.test_fns.names_code(s)
    unsure = spec.test_fns.unsure is not None and spec.test_fns.unsure(s)
    bodies: dict[str, str] = {}
    hooks: set[str] = set()
    tests: list[tuple[str, frozenset[str]]] = []
    helpers: list[tuple[str, frozenset[str]]] = []
    keep, at = [], 0
    for sp in spans:
        body = _SPACE.sub(" ", s.nc[sp.start:sp.end]).strip()
        bodies[sp.name] = (bodies[sp.name] + " | " if sp.name in bodies else "") + body
        used = _names(names_code[sp.head:sp.end]) | _names(s.text[sp.start:sp.head])
        if sp.kind == TEST:
            tests.append((sp.name, used))
        else:
            helpers.append((sp.name, used))
        if sp.kind == HOOK:
            hooks.add(sp.name)
        if sp.start >= at:  # outermost: a span inside the one before it is part of it
            keep.append((at, sp.start))
            at = sp.end
    keep.append((at, len(s.nc)))
    skeleton = _SPACE.sub(" ", _LINKS.sub("", "".join(s.nc[a:b] for a, b in keep))).strip()
    return _Index(bodies, frozenset(hooks), tuple(tests), skeleton, tuple(helpers), unsure)


def _index(path: str, text: bytes) -> _Index | None:
    lang = lang_of(path)
    decoded = textio.decode_outside(text)
    return memo.cached("fn_index", (lang, decoded), lambda: _compute(lang, decoded))


class _Diff(NamedTuple):
    names: frozenset[str]
    hooks: bool  # a fixture hook changed
    outside: bool  # the file changed outside its functions
    parsed: bool


def _diff(path: str, base: bytes | None, head: bytes | None) -> _Diff:
    b = _index(path, base) if base else _Index({}, frozenset(), (), "", ())
    h = _index(path, head) if head else _Index({}, frozenset(), (), "", ())
    if b is None or h is None:
        return _Diff(frozenset(), False, True, False)
    names = frozenset(n for n in {*b.bodies, *h.bodies} if b.bodies.get(n) != h.bodies.get(n))
    return _Diff(names, bool(names & (b.hooks | h.hooks)), b.skeleton != h.skeleton, True)


def tainted_from(changed: Sequence[str], files: Sequence[str], base_src: Mapping[str, bytes],
                 head_src: Mapping[str, bytes]) -> tuple[set[str], dict[str, set[str]]]:
    """(changed names, test file -> its own changed names) over the changed files; the names also
    reach through the unchanged functions of `files` (the changed files and their importers)."""
    names: set[str] = set()
    own: dict[str, set[str]] = {}
    for p in changed:
        if not is_fn_file(p):
            continue
        d = _diff(p, base_src.get(p), head_src.get(p))
        if is_fn_test(p):
            own[p] = set(d.names) | ({WHOLE} if d.hooks or d.outside else set())
        else:
            names |= d.names
            if d.outside:
                names.add(WHOLE + lang_of(p))
    spread = [(p, i) for p in files if is_fn_file(p) and p in head_src
              and (i := _index(p, head_src[p])) is not None]
    for p, i in spread:
        if i.unsure and not is_fn_test(p):
            names.add(WHOLE + lang_of(p))
    for _ in range(_ROUNDS):
        before = len(names)
        for _p, i in spread:
            names |= {n for n, used in i.helpers if used & names}
        if len(names) == before:
            break
    return names, own


def pick_fn_tests(path: str, text: bytes, tainted: set[str], why: dict[str, str] | None = None,
                  own_changed: set[str] | None = None) -> tuple[list[str], str | None]:
    """(the `path::name` nodes of a test file that reach a change, None), or ([path], why whole)."""
    why = {} if why is None else why
    own_changed = own_changed or set()
    i = _index(path, text)
    if i is None:
        return [path], "does not parse"
    if WHOLE in own_changed:
        return [path], "a fixture hook or code outside its test functions changed"
    if WHOLE + lang_of(path) in tainted:
        return [path], "a change outside any function reaches it"
    if not i.tests:
        return [path], "no test function found"
    if i.unsure:
        return [path], "dynamic dispatch or a computed source path may reach a change by no name"
    out: list[str] = []
    for name, used in i.tests:
        said = used & tainted
        if said or name in own_changed:
            node = f"{path}::{name}"
            out.append(node)
            why[node] = ("uses " + ", ".join(sorted(said))) if said else "changed"
    if not out:
        return [path], "no test function names a change"
    return out, None
