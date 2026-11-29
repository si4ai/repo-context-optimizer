"""Python import edges: `import` and `from ... import`, resolved by dotted module name.

An import resolves to the longest dotted prefix that names an in-repo
Python file; anything else (stdlib, third party, unresolved) is ignored.
Relative imports count. Files that do not parse add no edges (the Python
extractor already turns them into FILE error nodes).
"""
from __future__ import annotations

import ast
import warnings
from typing import Mapping, Sequence

from rco.lang.facts import RepoFacts
from rco.lang.python.extract import module_name


def _dotted_index(paths: Sequence[str]) -> dict[str, str]:
    """Dotted Python name -> repo path. A package's __init__.py wins over a same-named file."""
    out: dict[str, str] = {}
    for p in sorted(paths):
        if not p.endswith(".py"):
            continue
        name = module_name(p)
        if name == ".":
            continue
        if name not in out or p.endswith("/__init__.py"):
            out[name] = p
    return out


def _package_of(path: str) -> list[str]:
    name = module_name(path)
    parts = [] if name == "." else name.split(".")
    return parts if path.endswith("__init__.py") else parts[:-1]


def _resolve(dotted: str, index: Mapping[str, str]) -> str | None:
    parts = dotted.split(".")
    while parts:
        hit = index.get(".".join(parts))
        if hit is not None:
            return hit
        parts.pop()
    return None


def _local(path: str, dotted: str, index: Mapping[str, str]) -> str | None:
    """An absolute import read from the importing file's directory (sys.path[0])."""
    head = path.rpartition("/")[0]
    pkg = module_name(head + "/__init__.py") if head else "."
    if pkg == ".":
        return None  # the root is already where absolute imports resolve
    if f"{pkg}.{dotted.split('.')[0]}" not in index:
        return None  # only a file or package that sits beside the importer
    return _resolve(f"{pkg}.{dotted}", index)


def _import_refs(path: str, data: bytes) -> tuple[tuple, ...] | None:
    """The file's import statements, None when it does not parse.

    ("import", (names...)) or ("from", level, module, (names...)); they depend
    only on the file's bytes, so a replay run caches them (rco.core.memo).
    """
    def compute() -> tuple[tuple, ...] | None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(data, filename=path)
        except (SyntaxError, ValueError):
            return None
        refs: list[tuple] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                refs.append(("import", tuple(a.name for a in node.names)))
            elif isinstance(node, ast.ImportFrom):
                refs.append(("from", node.level, node.module, tuple(a.name for a in node.names)))
        return tuple(refs)
    from rco.core import memo
    return memo.cached("import_refs", (path, data), compute)


def file_imports(path: str, data: bytes, index: Mapping[str, str],
                 local: bool = False) -> tuple[str, ...]:
    """Repo paths of the in-repo files that path imports, sorted, unique.

    local=True also tries an unresolved absolute import against the file's
    own directory, as a script or a pytest test module run from there sees it.
    """
    refs = _import_refs(path, data)
    if refs is None:
        return ()
    hits: set[str] = set()
    for ref in refs:
        if ref[0] == "import":
            for name in ref[1]:
                t = _resolve(name, index) or (_local(path, name, index) if local else None)
                if t:
                    hits.add(t)
        else:
            _, level, module, names = ref
            if level:
                pkg = _package_of(path)
                up = level - 1
                if up > len(pkg):
                    continue  # beyond the top: unresolved
                base = pkg[: len(pkg) - up]
                if module:
                    base = base + module.split(".")
            else:
                base = (module or "").split(".")
            for name in names:
                cand = ".".join(base + [name]) if name != "*" else ""
                t = (index.get(cand) if cand else None) or _resolve(".".join(base), index)
                if t is None and local and not level and module:
                    t = _local(path, cand or module, index) or _local(path, module, index)
                if t:
                    hits.add(t)
    hits.discard(path)
    return tuple(sorted(hits))


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """The dotted index of the Python files that have sources: RepoFacts.py_index."""
    return {"py_index": _dotted_index([p for p in paths if p in sources])}


def byte_edges(path: str, data: bytes, f: RepoFacts, local: bool = False) -> tuple[str, ...]:
    """In-repo paths a Python file imports (ast reads the bytes, so encoding lines count)."""
    return file_imports(path, data, f.py_index, local)
