"""JavaScript and TypeScript: the code contract, import edges and test rules.

Edges: `import ... from "x"`, `import "x"`, `export ... from "x"`,
`require("x")`, `import("x")`. A relative specifier resolves against the
file's directory, trying the path as is, with each JS/TS extension, and as a
directory index. A bare specifier resolves when its first segment (or
`@scope/name`) is the `name` of an in-repo package.json.
"""
from __future__ import annotations

from rco.lang.js.edges import _js, index
from rco.lang.js.extract import JS_EXT, JsExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:
    stem = parts[-1].split(".")
    return "__tests__" in parts[:-1] or (len(stem) > 2 and stem[-2] in ("test", "spec"))


LANGUAGE = Language(
    name="js", exts=JS_EXT, extractor=JsExtractor(), index=index, edges=_js,
    manifests=("package.json",), root_manifests=("package.json",), is_test=is_test,
    build_files=("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "tsconfig.json"),
    decls=(r"function\s*\*?\s*{n}\s*[(<]",
           r"\b{n}\s*=\s*(?:async\s+)?(?:function\b|\(|[A-Za-z_$][\w$]*\s*=>)",
           r"^[ \t]*(?:(?:static|async|get|set|public|readonly|override)\s+)*{n}\s*[(<]"),
    fn_words={"js": "function ", "ts": "function "},
)
