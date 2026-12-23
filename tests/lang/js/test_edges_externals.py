"""External imports of one JS file (rco.lang.js.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_js_externals_are_the_packages_no_file_or_workspace_package_answers_to():
    files = {"package.json": '{"name": "app"}', "packages/ui/package.json": '{"name": "@acme/ui"}',
             "src/a.ts": ('import React from "react";\nimport { x } from "./b";\nimport fs from "node:fs";\n'
                          'import { y } from "@scope/pkg/sub";\nconst z = require("lodash/fp");\n'
                          'import "@/alias";\nimport "@acme/ui";\n// import "commented";\n'),
             "src/b.ts": "export const x = 1;\n"}
    assert _ext(files, "src/a.ts") == ("@scope/pkg", "lodash", "node:fs", "react")


def test_js_a_mocked_module_is_read_by_the_edge_rule_pass_too():
    files = {"package.json": "{}", "a.test.js": 'jest.mock("axios");\nimport x from "./x";\n', "x.js": ""}
    assert _ext(files, "a.test.js") == ("axios",)
