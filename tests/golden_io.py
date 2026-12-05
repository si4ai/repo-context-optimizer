"""Golden maps and forests, one node per line, without the registry-derived fields.

The extractor list and the hashes that cover it change whenever any language adds or
bumps an extractor, so pinning them made every language PR edit the same line of every
golden. They are checked against the registry here instead; the rest of the map is
compared as before. Regenerate with RCO_REGEN=1 and say why in the PR.
"""
import json
import os
import re
from pathlib import Path

from rco import extract

DERIVED = ("extractors", "module_hash", "tree_hash")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
_EXPANDED = 3  # root, modules, one module, its nodes: the node dicts below are one line each


def _derived_ok(o: object) -> None:
    if isinstance(o, dict):
        for k in ("module_hash", "tree_hash"):
            if k in o:
                assert _HASH.fullmatch(o[k]), (k, o[k])
        if "extractors" in o:
            assert o["extractors"] == [list(v) for v in extract.versions()]
        for v in o.values():
            _derived_ok(v)
    elif isinstance(o, list):
        for v in o:
            _derived_ok(v)


def strip(o: object) -> object:
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in DERIVED}
    if isinstance(o, list):
        return [strip(v) for v in o]
    return o


def _dump(o: object) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _render(o: object, depth: int = 0) -> str:
    if depth > _EXPANDED or not isinstance(o, (dict, list)) or not o:
        return _dump(o)
    pad, end = " " * (depth + 1), " " * depth
    if isinstance(o, dict):
        rows = [f"{pad}{_dump(k)}: {_render(v, depth + 1)}" for k, v in sorted(o.items())]
        return "{\n" + ",\n".join(rows) + "\n" + end + "}"
    return "[\n" + ",\n".join(pad + _render(v, depth + 1) for v in o) + "\n" + end + "]"


def render(got: bytes) -> bytes:
    obj = json.loads(got)
    _derived_ok(obj)
    return (_render(strip(obj)) + "\n").encode()


def check_golden(golden: Path, got: bytes) -> None:
    want = render(got)
    if os.environ.get("RCO_REGEN") == "1":
        golden.write_bytes(want)
    assert want == golden.read_bytes()
