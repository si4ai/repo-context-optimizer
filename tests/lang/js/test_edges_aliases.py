"""JavaScript and TypeScript aliases: tsconfig paths and baseUrl, package.json exports and imports."""
import json

from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith((".ts", ".tsx", ".js", ".mjs"))}


def test_a_tsconfig_paths_alias_with_a_star_resolves():
    g = _edges({
        "tsconfig.json": json.dumps({"compilerOptions": {"paths": {"@/*": ["src/*"], "@lib": ["src/lib/index.ts"]}}}),
        "src/util/strings.ts": "export const s = 1;\n",
        "src/lib/index.ts": "export const l = 1;\n",
        "src/app.ts": "import { s } from '@/util/strings';\nimport { l } from '@lib';\n",
    })
    assert g["src/app.ts"] == ("src/lib/index.ts", "src/util/strings.ts")


def test_paths_are_relative_to_baseurl_and_the_longest_prefix_wins():
    cfg = {"compilerOptions": {"baseUrl": "src", "paths": {"@a/*": ["one/*"], "@a/deep/*": ["two/*"]}}}
    g = _edges({
        "tsconfig.json": json.dumps(cfg),
        "src/one/deep/x.ts": "export const a = 1;\n",
        "src/two/x.ts": "export const b = 1;\n",
        "src/app.ts": "import a from '@a/deep/x';\n",
    })
    assert g["src/app.ts"] == ("src/two/x.ts",)


def test_a_bare_specifier_resolves_from_baseurl():
    g = _edges({
        "tsconfig.json": '{"compilerOptions": {"baseUrl": "."}}',
        "shared/format.ts": "export const f = 1;\n",
        "app/main.ts": "import { f } from 'shared/format';\n",
    })
    assert g["app/main.ts"] == ("shared/format.ts",)


def test_comments_trailing_commas_and_extends_are_read():
    base = '{\n  // shared\n  "compilerOptions": { "baseUrl": ".", "paths": { "~/*": ["lib/*",], }, },\n}\n'
    child = '{"extends": "../tsconfig.base.json", "compilerOptions": {"strict": true}}'
    g = _edges({
        "tsconfig.base.json": base,
        "pkg/tsconfig.json": child,
        "lib/x.ts": "export const x = 1;\n",
        "pkg/main.ts": "import { x } from '~/x';\n",
    })
    assert g["pkg/main.ts"] == ("lib/x.ts",)


def test_a_child_paths_map_replaces_the_parents():
    base = json.dumps({"compilerOptions": {"paths": {"@p/*": ["p/*"]}}})
    child = json.dumps({"extends": "./tsconfig.base.json", "compilerOptions": {"paths": {"@c/*": ["c/*"]}}})
    g = _edges({
        "tsconfig.base.json": base, "tsconfig.json": child,
        "p/x.ts": "export const x = 1;\n", "c/y.ts": "export const y = 1;\n",
        "a.ts": "import '@p/x';\nimport '@c/y';\n",
    })
    assert g["a.ts"] == ("c/y.ts",)


def test_a_solution_style_config_takes_the_paths_of_its_references():
    g = _edges({
        "tsconfig.json": '{"files": [], "references": [{"path": "./tsconfig.app.json"}]}',
        "tsconfig.app.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}',
        "src/a.ts": "export const a = 1;\n",
        "src/main.ts": "import { a } from '@/a';\n",
    })
    assert g["src/main.ts"] == ("src/a.ts",)


def test_the_nearest_config_applies_and_a_file_outside_it_does_not_see_it():
    g = _edges({
        "web/tsconfig.json": json.dumps({"compilerOptions": {"paths": {"@/*": ["src/*"]}}}),
        "web/src/a.ts": "export const a = 1;\n",
        "web/src/main.ts": "import '@/a';\n",
        "other/main.ts": "import '@/a';\n",
    })
    assert g["web/src/main.ts"] == ("web/src/a.ts",)
    assert g["other/main.ts"] == ()


def test_an_unresolved_alias_adds_no_edge():
    g = _edges({"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}',
                "src/main.ts": "import '@/missing';\nimport 'react';\n"})
    assert g["src/main.ts"] == ()


def _pkg(name: str, **extra) -> str:
    return json.dumps({"name": name, **extra})


def test_package_exports_map_a_subpath_and_a_pattern():
    g = _edges({
        "packages/ui/package.json": _pkg("@co/ui", exports={
            ".": {"types": "./src/types.ts", "import": "./src/index.ts"},
            "./button": "./src/button.ts",
            "./icons/*": "./src/icons/*.ts"}),
        "packages/ui/src/index.ts": "export const i = 1;\n",
        "packages/ui/src/button.ts": "export const b = 1;\n",
        "packages/ui/src/icons/star.ts": "export const s = 1;\n",
        "packages/ui/src/internal.ts": "export const n = 1;\n",
        "app/main.ts": "import '@co/ui';\nimport '@co/ui/button';\nimport '@co/ui/icons/star';\n",
    })
    assert g["app/main.ts"] == ("packages/ui/src/button.ts", "packages/ui/src/icons/star.ts",
                                "packages/ui/src/index.ts")


def test_an_exports_target_in_a_build_folder_falls_back_to_main_and_the_path():
    g = _edges({
        "lib/package.json": _pkg("lib", main="src/entry.ts", exports={".": "./dist/index.js"}),
        "lib/src/entry.ts": "export const e = 1;\n",
        "app/main.ts": "import 'lib';\n",
    })
    assert g["app/main.ts"] == ("lib/src/entry.ts",)


def test_package_imports_resolve_a_hash_specifier_from_the_nearest_package():
    g = _edges({
        "svc/package.json": _pkg("svc", imports={"#db/*": "./src/db/*.js", "#cfg": {"node": "./src/cfg.js"}}),
        "svc/src/db/pool.ts": "export const p = 1;\n",
        "svc/src/cfg.ts": "export const c = 1;\n",
        "svc/src/main.ts": "import '#db/pool';\nimport '#cfg';\n",
        "other/main.ts": "import '#cfg';\n",
    })
    assert g["svc/src/main.ts"] == ("svc/src/cfg.ts", "svc/src/db/pool.ts")
    assert g["other/main.ts"] == ()


def test_the_same_files_give_the_same_edges_twice():
    files = {"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}',
             "src/a.ts": "export const a = 1;\n", "src/m.ts": "import '@/a';\n"}
    assert _edges(files) == _edges(files)
