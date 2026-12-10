"""Python entry points: [project.scripts] in pyproject.toml, and a package's __main__.py."""
from __future__ import annotations

import tomllib
from typing import Mapping, Sequence

from rco.core import textio
from rco.core.modules import dir_of
from rco.core.module_name import module_name

PYPROJECT = "pyproject.toml"


def _scripts(sources: Mapping[str, bytes], index: Mapping[str, str],
             owner: Mapping[str, str]) -> dict[str, set[str]]:
    """Module id -> [project.scripts] names whose target lives there."""
    raw = sources.get(PYPROJECT)
    out: dict[str, set[str]] = {}
    if raw is None:
        return out
    try:
        scripts = tomllib.loads(textio.decode_outside(raw)).get("project", {}).get("scripts", {})
    except (tomllib.TOMLDecodeError, AttributeError):
        return out
    if not isinstance(scripts, dict):
        return out
    for name, target in scripts.items():
        mod = str(target).split(":", 1)[0].strip()
        path = index.get(mod)
        if path is not None:
            out.setdefault(owner.get(path, dir_of(path)), set()).add(str(name))
    return out


def entry_points(paths: Sequence[str], sources: Mapping[str, bytes],
                 owner: Mapping[str, str]) -> dict[str, set[str]]:
    """Module id -> its Python entry points: script names, and "__main__"."""
    index = {module_name(p): p for p in sorted(paths) if p.endswith(".py")}
    out = _scripts(sources, index, owner)
    for p in paths:
        if p.endswith("/__main__.py") or p == "__main__.py":
            out.setdefault(owner[p], set()).add("__main__")
    return out
