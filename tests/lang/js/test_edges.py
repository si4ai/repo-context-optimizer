"""JS/TS import edges (rco.lang.js.edges)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_js_ts_edges():
    files = {
        "web/a.ts": ('import { b } from "./b";\nimport type { T } from "../types/t";\n'
                     'export * from "./c.js";\nconst d = require("./d");\n'
                     '// import "./dead";\nconst s = "import x from \'./str\'";\n'
                     'import ui from "@acme/ui/button";\nimport lodash from "lodash";\n'),
        "web/b.ts": "", "types/t.d.ts": "", "types/t.ts": "", "web/c.ts": "", "web/d/index.js": "",
        "web/dead.ts": "", "web/str.ts": "",
        "packages/ui/package.json": '{"name": "@acme/ui"}', "packages/ui/button.tsx": "",
    }
    assert _edges(files, "web/a.ts") == ("packages/ui/button.tsx", "types/t.ts", "web/b.ts",
                                         "web/c.ts", "web/d/index.js")
