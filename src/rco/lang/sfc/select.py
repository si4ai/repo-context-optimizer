"""Changed names of a Vue, Svelte or Astro component, for narrowing the JS/TS tests that use it.

A component's functions live in its `<script>` blocks (and an Astro file's frontmatter). The
script part is read with the JS/TS function rule, so a changed script function is a changed
name like one in a `.ts` file.

Precision-vs-recall tradeoff: test selection is recall-biased. A component test usually mounts
the component and names none of its functions, so a changed function that the template can
reach (its name is in the markup, or a function the markup names calls it, directly or through
other script functions) is not narrowed: the component's change counts as outside any function
and the JS/TS tests it reaches run whole. The same holds when the markup changed, when the
script changed outside its functions, when a block loads its code from `src=`, or when the
script/markup boundary is unclear (an unclosed `<script`). Only a changed script function that
the markup cannot reach narrows to the tests that name it.
"""
from __future__ import annotations

import re

from rco.lang.sfc.blocks import _FRONTMATTER, _SCRIPT, _no_comments, script_part, src_refs

_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_OPEN_SCRIPT = re.compile(r"<script(?=[\s>])", re.I)
_CLOSE_SCRIPT = re.compile(r"</script\s*>", re.I)
_ROUNDS = 12


def _markup(path: str, text: str) -> str:
    """text with its script blocks (and Astro frontmatter) blanked: the template, markup and style."""
    clean = _no_comments(text)
    out = list(text)
    spans = []
    markup = 0
    if path.endswith(".astro"):
        fm = _FRONTMATTER.match(clean)
        if fm:
            spans.append((fm.start(), fm.end()))
            markup = fm.end()
    for m in _SCRIPT.finditer(clean, markup):
        spans.append((m.start(), m.end()))
    drop = set()
    for a, b in spans:
        drop.update(k for k in range(a, b) if out[k] != "\n")
    # the script is cut out, not blanked, so a longer script body is not a markup change
    return "".join(c for k, c in enumerate(out) if k not in drop)


def _ambiguous(path: str, text: str) -> bool:
    clean = _no_comments(text)
    if len(_OPEN_SCRIPT.findall(clean)) != len(_CLOSE_SCRIPT.findall(clean)):
        return True
    return any(not r.endswith((".css", ".scss")) for r in src_refs(text))


def changed(path: str, base: bytes | None, head: bytes | None,
            funcs) -> tuple[set[str], bool]:
    """(changed script function names, True when the change must run the reached tests whole).

    funcs(data, path) maps function names to bodies, the JS/TS rule.
    """
    from rco.core import textio
    b = textio.decode_outside(base) if base else ""
    h = textio.decode_outside(head) if head else ""
    if (b and _ambiguous(path, b)) or (h and _ambiguous(path, h)):
        return set(), True
    bs, _ = script_part(path, b) if b else ("", False)
    hs, ts = script_part(path, h) if h else ("", False)
    lang_path = "a.ts" if ts else "a.js"
    fb = funcs(textio.encode_outside(bs), lang_path) if bs.strip() else {}
    fh = funcs(textio.encode_outside(hs), lang_path) if hs.strip() else {}
    names = {n for n in set(fb) | set(fh) if fb.get(n) != fh.get(n)}
    # the script outside its functions, compared with the function bodies cut out
    if _outside(bs, fb) != _outside(hs, fh):
        return names, True
    if _markup(path, b) != _markup(path, h):
        return names, True
    if not names:
        return names, b != h
    markup_names = set(_IDENT.findall(_markup(path, h))) | set(_IDENT.findall(_markup(path, b)))
    reach = set(markup_names)
    helpers = {**fb, **fh}
    for _ in range(_ROUNDS):
        before = len(reach)
        for n, body in helpers.items():
            if n in reach:
                reach |= set(_IDENT.findall(body))
        if len(reach) == before:
            break
    # a function the markup names, or one called from such a function, is template-reachable
    if names & reach:
        return names, True
    return names, False


def _outside(script: str, funcs: dict[str, str]) -> str:
    """The script with each function body removed, to see a change outside the functions."""
    out = script
    for body in funcs.values():
        body = body.strip()
        if body:
            out = out.replace(body, " ", 1)
    return re.sub(r"\s+", " ", out).strip()


def script_text(path: str, text: str) -> str:
    """The component's script part (and Astro frontmatter), all else blanked."""
    return script_part(path, text)[0]
