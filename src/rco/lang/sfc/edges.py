"""Import edges of one single-file component (rules in rco.lang.sfc): the JS/TS and CSS rules on its parts."""
from __future__ import annotations

from typing import Mapping

from rco.core.modules import dir_of
from rco.lang.css.edges import _css
from rco.lang.facts import RepoFacts
from rco.lang.js.edges import _js, _js_externals
from rco.lang.resolve_path import join_dir
from rco.lang.sfc.blocks import script_part, src_refs, style_part


def _sfc(path: str, text: str, f: RepoFacts) -> set[str]:
    script, _ = script_part(path, text)
    hits = _js(path, script, f) if script.strip() else set()
    style = style_part(text)
    if style.strip():
        hits |= _css(path, style, f)
    for ref in src_refs(text):
        p = join_dir(dir_of(path), ref.split("?", 1)[0])
        if p is not None and p in f.paths:
            hits.add(p)
    return hits


def _sfc_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    script, _ = script_part(path, text)
    return _js_externals(path, script, f) if script.strip() else set()


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Components read no manifest of their own: the JS/TS index (package.json) serves them."""
    return {}
