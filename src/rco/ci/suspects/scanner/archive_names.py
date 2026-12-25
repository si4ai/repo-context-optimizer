from __future__ import annotations

import re
from rco.ci import suspect_rules as R
from rco.ci import suspect_text as T
from rco.ci.suspects.report import (
    Hit,
    MAX_SCAN_CHARS,
    MINIFIED_LINE,
    _COMMENT,
    _code_marks,
    _is_code,
    _snippet,
)

_ARCHIVE_TOP = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._]*?)-\d[^-]*$")


def archive_name_hits(paths: Iterable[str]) -> list[tuple[Hit, str]]:
    """A package unpacked from an archive (sdist or npm tarball) has one top folder named
    name-version. When that is the only top folder, and it holds the manifest that names the
    package or the archive's package/ folder, the name is checked like a manifest name."""
    tops = {p.split("/", 1)[0] for p in paths if "/" in p}
    if len(tops) != 1 or any("/" not in p for p in paths):
        return []
    top = next(iter(tops))
    m = _ARCHIVE_TOP.match(top)
    if not m:
        return []
    inner = {p.split("/", 2)[1] for p in paths if p.count("/") >= 1}
    if not (inner & {"package.json", "PKG-INFO", "pyproject.toml", "setup.py", "setup.cfg", "package"}):
        return []
    name = m.group(1)
    near = T.near_popular(name)
    if near is None:
        return []
    pop, d = near
    edits = "one edit" if d == 1 else f"{d} edits"
    first = min(p for p in paths if p.startswith(top + "/"))
    return [(Hit(1, "typosquat-package", 9, "medium",
                f"the archive folder name {top} gives the package name {name}, {edits} from the well-known package {pop}",
                first), top)]


def _own_name_hit(path: str, lines: list[str]) -> list[Hit]:
    if R.VENDOR_DIR.search(path):
        return []
    got = T.own_name(path, "\n".join(lines))
    if got is None:
        return []
    i, name = got
    near = T.near_popular(name)
    if near is None:
        return []
    p, d = near
    edits = "one edit" if d == 1 else f"{d} edits"
    return [Hit(i, "typosquat-package", 9, "medium",
                f"the package name {name} is {edits} from the well-known package {p}",
                _snippet(lines[i - 1], False))]
