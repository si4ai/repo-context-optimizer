"""The stub edges every file gets beside its language's own (rules in rco.lang.stubs)."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Mapping, Sequence

from rco.core import textio
from rco.core.module_name import module_name
from rco.lang.facts import RepoFacts
from rco.lang.stubs.generated import go_import, refs, stub_stem

PROTO = ".proto"
PYI = ".pyi"
_TYPECHECK = re.compile(rb"^\s*(?:import|from)\s+(?:mypy|pytest_mypy_plugins)\b|\bmypy\.(?:api|stubtest)\b"
                        rb"|[\"'](?:mypy|pyright|basedpyright|pytype|stubtest)[\"'\s]", re.M)


def _trailing_dirs(a: str, b: str) -> int:
    """How many directories at the end of two paths' directories agree."""
    x, y = a.split("/")[:-1], b.split("/")[:-1]
    n = 0
    while n < min(len(x), len(y)) and x[-1 - n] == y[-1 - n]:
        n += 1
    return n


def _best(stub: str, protos: Sequence[str]) -> tuple[str, ...]:
    """The protos a stub was generated from: those whose directories end most like the stub's."""
    if len(protos) <= 1:
        return tuple(protos)
    best = max(_trailing_dirs(stub, p) for p in protos)
    return tuple(sorted(p for p in protos if _trailing_dirs(stub, p) == best))


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Stub -> contract, generated names -> contracts, and the Python stub files."""
    from rco.lang.proto.edges import options
    stems: dict[str, list[str]] = {}
    stems_ci: dict[str, list[str]] = {}
    names: dict[str, dict[str, list[str]]] = {"stem": {}, "go": {}, "java": {}, "cs": {}, "rs": {}}
    for p in sorted(paths):
        if not p.endswith(PROTO):
            continue
        stem = PurePosixPath(p).stem
        stems.setdefault(stem, []).append(p)
        stems_ci.setdefault(stem.lower(), []).append(p)
        names["stem"].setdefault(stem, []).append(p)
        if p not in sources:
            continue
        opts = options(textio.decode_outside(sources[p], strip_bom=True))
        for kind, key in (("go", go_import(opts.get("go_package", ""))), ("java", opts.get("java_package", "")),
                          ("cs", opts.get("csharp_namespace", "")), ("rs", opts.get("package", ""))):
            if key:
                names[kind].setdefault(key, []).append(p)
    contract: dict[str, tuple[str, ...]] = {}
    for p in sorted(paths):
        stem = stub_stem(p)
        if stem is None:
            continue
        if stem in stems:
            contract[p] = _best(p, stems[stem])
        elif p.endswith((".java",)) and stem.lower() in stems_ci:
            # recall-biased: a Java generated stub links every .proto whose stem matches
            # without case, so a test that imports the stub still sees the schema change
            contract[p] = _best(p, stems_ci[stem.lower()])
    pys = {p for p in paths if p.endswith(".py")}
    pyi = sorted(p for p in paths if p.endswith(PYI))
    # a stub-only module (a compiled extension's .pyi): the name an import uses -> its .pyi
    alone = {module_name(p): p for p in pyi if p[:-1] not in pys}
    return {"stub_contract": contract,
            "stub_names": {k: {key: tuple(v) for key, v in d.items()} for k, d in names.items() if d},
            "pyi_index": alone, "pyi_files": tuple(pyi)}


def stub_edges(path: str, data: bytes, f: RepoFacts, got: Sequence[str], local: bool = False) -> set[str]:
    """The stub edges of one file, beside `got`, its language's own edges."""
    out: set[str] = set(f.stub_contract.get(path, ()))
    out.update(f.gql_generated.get(path, ()))
    if f.stub_names and not path.endswith(PROTO):
        for kind, key in refs(path, data):
            hit = f.stub_names.get(kind, {}).get(key)
            if hit:
                out.update(hit)
    if f.pyi_files and path.endswith((".py", PYI)):
        out.update(g[:-3] + PYI for g in got if g.endswith(".py") and g[:-3] + PYI in f.paths)
        if f.pyi_index:
            from rco.lang.python.edges import file_imports
            out.update(file_imports(path, data, f.pyi_index, local))
        if path.endswith(".py") and _TYPECHECK.search(data):
            out.update(f.pyi_files)
    out.discard(path)
    return out
