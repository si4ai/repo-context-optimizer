"""Single-file component import edges (rco.lang.sfc.edges), card 1426."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_vue_script_blocks_style_and_src_attributes():
    files = {
        "pkg/package.json": '{"name": "@acme/ui", "main": "src/index.ts"}',
        "pkg/src/index.ts": "", "app/use.ts": "", "app/setup.ts": "", "app/x.css": "", "app/y.css": "",
        "app/Child.vue": "", "app/tpl.html": "", "app/ext.ts": "", "app/old.ts": "",
        "app/Comp.vue": ('<template src="./tpl.html"></template>\n'
                         "<!-- <script>import './old'</script> -->\n"
                         '<script lang="ts">\nexport { helper } from "./use";\n</script>\n'
                         '<script setup lang="ts">\nimport Child from "./Child.vue";\n'
                         'import { a } from "@acme/ui";\nimport("./setup");\n</script>\n'
                         '<script src="./ext.ts"></script>\n'
                         "<style scoped>\n@import './x.css';\n</style>\n"
                         '<style src="./y.css"></style>\n'),
    }
    assert _edges(files, "app/Comp.vue") == ("app/Child.vue", "app/ext.ts", "app/setup.ts", "app/tpl.html",
                                             "app/use.ts", "app/x.css", "app/y.css", "pkg/src/index.ts")


def test_markup_is_not_read():
    files = {"a.ts": "", "b.ts": "",
             "C.svelte": ('<script>\n  import "./a";\n</script>\n'
                          '<p>import x from "./b"</p>\n{@html "require(\'./b\')"}\n')}
    assert _edges(files, "C.svelte") == ("a.ts",)


def test_svelte_module_script_and_ts_imported_with_js_suffix():
    files = {"lib/state.svelte.ts": "", "lib/util.ts": "",
             "lib/X.svelte": ('<script module lang="ts">\n  export { util } from "./util.js";\n</script>\n'
                              '<script lang="ts">\n  import { s } from "./state.svelte.js";\n</script>\n')}
    assert _edges(files, "lib/X.svelte") == ("lib/state.svelte.ts", "lib/util.ts")


def test_astro_frontmatter_and_client_script():
    files = {"src/Hello.astro": "", "src/greet.ts": "", "src/client.ts": "",
             "src/Page.astro": ('---\nimport Hello from "./Hello.astro";\nimport { greet } from "./greet";\n---\n'
                                '<Hello />\n<script>\n  import "./client";\n</script>\n')}
    assert _edges(files, "src/Page.astro") == ("src/Hello.astro", "src/client.ts", "src/greet.ts")


def test_a_ts_file_reaches_a_component_by_its_full_name():
    files = {"src/Button.vue": "<template><button/></template>\n",
             "src/index.ts": 'export { default as Button } from "./Button.vue";\n'}
    assert _edges(files, "src/index.ts") == ("src/Button.vue",)


def test_a_file_with_no_script_has_no_edges():
    assert _edges({"Plain.vue": "<template><p>hi</p></template>\n"}, "Plain.vue") == ()


def test_an_unimported_component_selects_no_test_and_does_not_run_all(tmp_path):
    import sys
    from pathlib import Path
    from rco.ci.affected import affected
    from rco.core import fixture
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tools import select_truth
    src = select_truth.files("sfc")  # tests/fixtures/select/sfc: Lonely.vue is imported by nothing
    repo, base = fixture.make_repo(tmp_path / "sfc", src)
    head = fixture.commit(repo, select_truth.mutate(src, {"file": "src/Lonely.vue", "old": "nobody", "new": "no one"}),
                          message="lonely")
    got = affected(repo, base, head)
    assert not got.run_all and got.tests == ()
