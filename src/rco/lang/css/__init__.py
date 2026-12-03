"""CSS: extract.py and edges.py (card 1369). The LANGUAGE spec is in rco.registry (see rco.lang).

Edges: `@import` with a literal path (`"x.css"`, `'x.css'` or `url(x.css)`)
and `url()` of another stylesheet, relative to the file's directory. A URL
with a scheme (`http:`, `data:`, `chrome:`), a root-relative path, or a path
not in the repo adds no edge. Class and id use from HTML, JS and TS is not
linked. CSS has no build manifest and no test files.
"""
