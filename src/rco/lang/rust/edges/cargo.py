from __future__ import annotations

import posixpath
import tomllib
from typing import Mapping
from rco.core import textio
from rco.core.modules import dir_of
from rco.core.reader import BaseReader
from rco.core.sources import Sources

from .syntax import _join

def _parse_cargo_bytes(data: bytes) -> dict | None:
    try:
        doc = tomllib.loads(textio.decode_outside(data, strip_bom=True))
    except tomllib.TOMLDecodeError:
        return None
    pkg = doc.get("package")
    if not isinstance(pkg, dict) or not isinstance(pkg.get("name"), str):
        return None
    lib_t = doc.get("lib") if isinstance(doc.get("lib"), dict) else {}
    targets: list[str] = []
    for kind in ("bin", "test", "example", "bench"):
        for t in doc.get(kind, ()) if isinstance(doc.get(kind), list) else ():
            if isinstance(t, dict) and isinstance(t.get("path"), str):
                targets.append(t["path"])
    return {
        "name": pkg["name"],
        "lib_path": lib_t.get("path") if isinstance(lib_t.get("path"), str) else None,
        "lib_name": lib_t.get("name") if isinstance(lib_t.get("name"), str) else None,
        "targets": targets,
        "build": pkg.get("build") if isinstance(pkg.get("build"), str) else None,
    }


class _CargoReader(BaseReader):
    """Manifest package and target paths, kept by blob id (card 1603)."""

    name = "rust_cargo_toml"
    code = ("rco.lang.rust.edges",)

    def build(self, path: str, data: bytes, **ctx) -> object:
        return _parse_cargo_bytes(data)


def _roots(paths: frozenset[str], sources: Mapping[str, bytes]
           ) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    """(lib crate name -> lib root, roots, auto-found roots, src dirs) from every Cargo.toml."""
    crates: dict[str, str] = {}
    roots: list[str] = []
    auto: list[str] = []
    src_dirs: list[str] = []
    cargo_paths = [p for p in sorted(paths) if p.rsplit("/", 1)[-1] == "Cargo.toml" and p in sources]
    if isinstance(sources, Sources):
        parsed = sources.reader.like(_CargoReader).get(sources, cargo_paths) if cargo_paths else {}
    else:
        parsed = {p: _parse_cargo_bytes(sources[p]) for p in cargo_paths}
    for p in cargo_paths:
        info = parsed.get(p)
        if not info:
            continue
        d = dir_of(p)
        src_dirs.append(_join(d, "src"))

        def at(rel: object) -> str | None:
            if not isinstance(rel, str):
                return None
            t = posixpath.normpath(_join(d, rel))
            return t if t in paths else None

        lib = at(info["lib_path"]) or at("src/lib.rs")
        if lib:
            name = info["lib_name"] or info["name"]
            crates.setdefault(name.replace("-", "_"), lib)
            roots.append(lib)
        for rel in info["targets"]:
            r = at(rel)
            if r:
                roots.append(r)
        for r in (at("src/main.rs"), at(info["build"]) or at("build.rs")):
            if r:
                roots.append(r)
        for sub in ("src/bin", "tests", "examples", "benches"):
            base = _join(d, sub) + "/"
            for q in sorted(paths):
                rest = q[len(base):] if q.startswith(base) else ""
                if rest.endswith(".rs") and (rest.count("/") == 0 or
                                             (rest.count("/") == 1 and rest.endswith("/main.rs"))):
                    (roots if sub == "src/bin" else auto).append(q)
    return crates, roots, auto, src_dirs
