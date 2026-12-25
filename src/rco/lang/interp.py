"""Code inside string interpolations, made visible to name matching.

The scanners blank string text in the code mask, and an interpolation is code that runs:
Ruby `"#{get(k)}"`, Swift `"\\(get(k))"`. A test or a caller that names a function only inside
an interpolation would otherwise look as if it did not use it. Test selection is recall-biased
(it would rather keep a test that may be affected than drop one that fails), so the names in an
interpolation count as used. The interpolation body is copied from `nc` (comments blanked,
strings kept), so a comment inside it adds no name, and a nested interpolation comes with it.
A `#{` in a single-quoted Ruby string, which does not interpolate, is read the same way: it can
only add a name, never drop one.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan


def _close(nc: str, j: int, opener: str, closer: str) -> int:
    """Index after the closer that matches an opener whose body starts at j."""
    n, d = len(nc), 1
    while j < n:
        c = nc[j]
        if c == opener:
            d += 1
        elif c == closer:
            d -= 1
            if d == 0:
                return j + 1
        j += 1
    return n


def visible(s: Scan, opener: re.Pattern[str], open_ch: str, close_ch: str) -> str:
    """s.code with the body of each interpolation that opener finds in s.nc copied back in."""
    out = list(s.code)
    for m in opener.finditer(s.nc):
        end = _close(s.nc, m.end(), open_ch, close_ch)
        body_end = end - 1 if end <= len(s.nc) and s.nc[end - 1:end] == close_ch else end
        out[m.end():body_end] = s.nc[m.end():body_end]
    return "".join(out)
