"""CSS: the code contract and import edges (card 1369).

Edges: `@import` with a literal path (`"x.css"`, `'x.css'` or `url(x.css)`)
and `url()` of another stylesheet, relative to the file's directory. A URL
with a scheme (`http:`, `data:`, `chrome:`), a root-relative path, or a path
not in the repo adds no edge. Class and id use from HTML, JS and TS is not
linked. CSS has no build manifest and no test files.
"""
from __future__ import annotations

from rco.lang.css.edges import _css, index
from rco.lang.css.extract import CSS_EXT, CssExtractor
from rco.lang.spec import Language


def calls(body: str) -> set[str]:
    """CSS declares no functions, so a body calls nothing."""
    return set()


LANGUAGE = Language(
    name="css", exts=CSS_EXT, extractor=CssExtractor(), index=index, edges=_css, calls=calls,
)
