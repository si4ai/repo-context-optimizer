"""Swift string interpolation `\\(...)` and the raw `\\#(...)` (rules in rco.lang.interp)."""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.interp import visible

_OPEN = re.compile(r"\\(?:#+\(|\()")


def names_code(s: Scan) -> str:
    """The code mask with the code inside `\\(...)` interpolations visible."""
    return visible(s, _OPEN, "(", ")")
