"""js and ts edges from module mocks, require.resolve, new URL, and import.meta.glob."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith((".ts", ".js"))}


LIB = {"src/mods/a.ts": "export const a = 1\n", "src/mods/sub/b.ts": "export const b = 2\n", "src/mods/c.css": "",
       "src/util.ts": "export const u = 1\n", "other/x.ts": "export const x = 1\n"}


def test_jest_and_vi_mock_with_a_literal_module_are_edges():
    test = 'jest.mock("./util");\nvi.mock(\'./mods/a\', () => ({}));\njest.doMock("./mods/sub/b");\n'
    assert _edges({**LIB, "src/app.test.ts": test})["src/app.test.ts"] == (
        "src/mods/a.ts", "src/mods/sub/b.ts", "src/util.ts")


def test_require_resolve_and_new_url_import_meta_url_are_edges():
    app = ('const p = require.resolve("./util");\n'
           'const u = new URL("./mods/a.ts", import.meta.url);\n'
           'const w = new Worker(new URL("./mods/sub/b.ts", import.meta.url));\n')
    assert _edges({**LIB, "src/app.ts": app})["src/app.ts"] == (
        "src/mods/a.ts", "src/mods/sub/b.ts", "src/util.ts")


def test_a_literal_import_meta_glob_matches_the_files_under_its_pattern():
    app = 'const m = import.meta.glob("./mods/*.ts");\nconst n = import.meta.glob(\'./mods/**/*.ts\');\n'
    assert _edges({**LIB, "src/app.ts": app})["src/app.ts"] == ("src/mods/a.ts", "src/mods/sub/b.ts")
    assert _edges({**LIB, "src/app.ts": 'import.meta.glob("./mods/*.ts")'})["src/app.ts"] == ("src/mods/a.ts",)
    assert _edges({**LIB, "src/app.ts": 'import.meta.glob("../other/?.ts")'})["src/app.ts"] == ("other/x.ts",)
    assert _edges({**LIB, "src/app.ts": 'import.meta.glob("./{mods/a,util}.ts")'})["src/app.ts"] == (
        "src/mods/a.ts", "src/util.ts")
    assert _edges({**LIB, "src/app.ts": 'import.meta.glob(["./mods/*.ts", "../other/*.ts"])'})["src/app.ts"] == (
        "other/x.ts", "src/mods/a.ts")


def test_only_a_spelled_out_in_repo_module_is_read():
    test = ('jest.mock(name);\njest.mock("./missing");\njest.mock("lodash");\njest.mock(`./util`);\n'
            '// jest.mock("./util")\nconst s = \'jest.mock("./util")\';\n')
    assert _edges({**LIB, "src/app.test.ts": test})["src/app.test.ts"] == ()
    app = ('import.meta.glob(dir + "/*.ts");\n'
           'import.meta.glob("/src/mods/*.ts");\nimport.meta.glob("./nowhere/*.ts");\n// import.meta.glob("./mods/*.ts")\n')
    assert _edges({**LIB, "src/app.ts": app})["src/app.ts"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "src/app.ts": 'import.meta.glob("./mods/*.ts"); jest.mock("./util");\n'}
    assert _edges(files) == _edges(files)
