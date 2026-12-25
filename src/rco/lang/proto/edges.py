"""Import edges of one .proto file, and the repo facts they need (rules in rco.lang.proto)."""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Mapping

from rco.lang.facts import RepoFacts, _common_dirs
from rco.lang.proto.extract import PROTO_EXT, tokens, unquote

_OPTIONS = ("go_package", "java_package", "csharp_namespace", "java_outer_classname")


def imports(text: str) -> list[str]:
    """The import paths of a .proto file, in order (`public` and `weak` too)."""
    t = tokens(text)
    out: list[str] = []
    for i, tok in enumerate(t):
        if tok == "import" and (i == 0 or t[i - 1] in (";", "}")):
            j = i + 1 + (t[i + 1:i + 2] in (["public"], ["weak"]))
            if j < len(t) and t[j][:1] in "\"'":
                out.append(unquote(t[j]))
    return out


def options(text: str) -> dict[str, str]:
    """A .proto file's `package` and the file options generated code is named by."""
    t = tokens(text)
    out: dict[str, str] = {}
    for i, tok in enumerate(t):
        if i and t[i - 1] not in (";", "}"):
            continue
        if tok == "package" and i + 1 < len(t):
            out["package"] = t[i + 1]
        elif tok == "option" and i + 3 < len(t) and t[i + 1] in _OPTIONS and t[i + 2] == "=":
            out[t[i + 1]] = unquote(t[i + 3])
    return out


def resolve(spec: str, importer: str, f: RepoFacts) -> list[str]:
    """Repo .proto paths an import path names: the path itself or one ending in `/spec`."""
    spec = spec.removeprefix("./")
    name = spec.rsplit("/", 1)[-1]
    cands = [p for p in f.proto_files.get(name, ()) if p == spec or p.endswith("/" + spec)]
    if len(cands) <= 1:
        return cands
    # the include root a candidate implies (its path minus spec): the importer's own root wins
    mine = [p for p in cands if importer.startswith(p[: len(p) - len(spec)])]
    if mine:
        best = max(len(p) - len(spec) for p in mine)
        return sorted(p for p in mine if len(p) - len(spec) == best)
    best = max(_common_dirs(importer, p) for p in cands)
    near = sorted(p for p in cands if _common_dirs(importer, p) == best)
    return near if best else sorted(cands)


def _proto(path: str, text: str, f: RepoFacts) -> set[str]:
    hits: set[str] = set()
    for spec in imports(text):
        hits.update(resolve(spec, path, f))
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """.proto file name -> its repo paths."""
    by: dict[str, list[str]] = {}
    for p in sorted(paths):
        if p.endswith(PROTO_EXT):
            by.setdefault(PurePosixPath(p).name, []).append(p)
    return {"proto_files": {k: tuple(v) for k, v in by.items()}}


def _proto_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """import paths of a .proto file that resolve to no repo .proto file (for example google/protobuf/...)."""
    return {spec for spec in imports(text) if not resolve(spec, path, f)}
