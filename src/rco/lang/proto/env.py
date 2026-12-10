"""`probe:proto`: the protobuf compilers a run can generate stubs with (rco.ci.env, card 1427).

A test that builds its stubs at run time (a Makefile target, a build
script, prost-build, grpcio-tools) gets code from whichever compiler it
finds, so the probe hashes `protoc --version` and `buf --version`, each or
`absent` when the tool is not on PATH (no compiler is a state, not an
unknown: the stubs then come from the tree or a package the language's lock
already keys), plus the well-known types `protoc` ships beside it
(`../include/google/protobuf/*.proto`), which every `import
"google/protobuf/..."` reads. grpcio-tools' bundled compiler is a Python
package: its version is in Python's installed set (probe:python).
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from rco.core import textio

TOOLS = (("protoc", "--version"), ("buf", "--version"))


def probe(top: Path, run: Callable[[list[str]], bytes | None]) -> bytes | None:
    """The bytes to hash: each compiler's version (or `absent`) and protoc's well-known types;
    None when a compiler on PATH fails or times out."""
    out: list[bytes] = []
    for tool, flag in TOOLS:
        if shutil.which(tool) is None:
            out.append(textio.key_bytes(f"{tool}: absent"))
            continue
        got = run([tool, flag])
        if got is None:
            return None
        out.append(textio.key_bytes(f"{tool}: ") + got)
    exe = shutil.which("protoc")
    if exe:
        inc = Path(exe).resolve().parent.parent / "include" / "google" / "protobuf"
        for p in sorted(inc.glob("*.proto")) if inc.is_dir() else ():
            try:
                out.append(textio.key_bytes(f"wkt {p.name}\n") + p.read_bytes())
            except OSError:
                continue
    return b"\0".join(out)
