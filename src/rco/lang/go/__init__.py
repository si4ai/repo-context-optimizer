"""Go: the code contract, import edges and test rules.

Edges: an import path under a go.mod `module` path maps to that directory.
A file names another package's symbol as pkg.Name, and the files of one
directory are one package.
"""
from __future__ import annotations

from rco.lang.go.edges import _go, index
from rco.lang.go.extract import GO_EXT, GoExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:
    return parts[-1].endswith("_test.go")


LANGUAGE = Language(
    name="go", exts=GO_EXT, extractor=GoExtractor(), index=index, edges=_go,
    manifests=("go.mod",), is_test=is_test, build_files=("go.mod", "go.sum"),
    decls=(r"^func\s*(?:\([^)]*\)\s*)?{n}\s*[\[(]",),
    fn_words={"go": "func "}, package_scope=True,
)
