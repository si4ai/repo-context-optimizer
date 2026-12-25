"""Import edges of one CSS file (spec in rco.registry): @import and url() of a stylesheet."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _norm
from rco.core.modules import dir_of

# @import "x.css"; @import 'x.css'; @import url(x.css); url("x.css") anywhere
_IMPORT = re.compile(r"@import\s+(?:url\(\s*)?(?P<q>[\"']?)(?P<ref>[^\"')\s;]+)(?P=q)", re.I)
_URL = re.compile(r"\burl\(\s*(?P<q>[\"']?)(?P<ref>[^\"')\s]+)(?P=q)\s*\)", re.I)
_SCHEME = re.compile(r"^[a-zA-Z][\w+.-]*:|^//")


def _target(path: str, ref: str, f: RepoFacts) -> str | None:
    """The repo path a literal reference names, relative to the file; None when not in the repo."""
    ref = ref.split("#", 1)[0].split("?", 1)[0]
    if not ref or _SCHEME.match(ref) or ref.startswith("/") or "$" in ref or "{" in ref:
        return None
    here = dir_of(path)
    p = _norm(posixpath.join("" if here == "." else here, ref))
    return p if p is not None and p in f.paths else None


def _css(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "css")
    hits: set[str] = set()
    for rx, sheet_only in ((_IMPORT, False), (_URL, True)):
        for m in rx.finditer(s.nc):
            if s.code[m.start()] == " ":  # inside a string or comment
                continue
            t = _target(path, m.group("ref"), f)
            if t is not None and (not sheet_only or t.endswith(".css")):
                hits.add(t)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """CSS reads no manifest: every edge comes from the file itself."""
    return {}


def calls(body: str) -> set[str]:
    """CSS declares no functions, so a body calls nothing."""
    return set()


def _css_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """external @import specifiers (URLs or package names) that resolve to no repo file."""
    s = scan(text, "css")
    out: set[str] = set()
    for m in _IMPORT.finditer(s.nc):
        if s.code[m.start()] == " ":
            continue
        ref = m.group("ref").split("#", 1)[0].split("?", 1)[0]
        if not ref or ref.startswith((".", "/")) or "$" in ref or "{" in ref:
            continue
        if _target(path, ref, f) is None:
            out.add(ref)
    return out
