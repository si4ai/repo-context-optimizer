"""The script and style parts of a component (rco.lang.sfc.blocks), card 1426: blanked in place."""
from rco.lang.sfc.blocks import script_part, src_refs, style_part

VUE = ('<template>\n  <p>{{ msg }}</p>\n</template>\n'
       '<!-- <script>import "./old"</script> -->\n'
       '<script setup lang="ts">\nimport A from "./A.vue";\n</script>\n'
       "<style scoped>\n.p { color: red; }\n</style>\n")


def test_only_script_bodies_survive_and_offsets_are_kept():
    part, ts = script_part("C.vue", VUE)
    assert ts and len(part) == len(VUE) and part.count("\n") == VUE.count("\n")
    assert part.split("\n")[5] == 'import A from "./A.vue";'
    assert "msg" not in part and "old" not in part and "color" not in part


def test_plain_script_is_not_typescript_and_a_tag_name_prefix_is_not_a_script():
    part, ts = script_part("C.svelte", "<scripts-x>import x from 'y'</scripts-x>\n<script>let a = 1;</script>\n")
    assert not ts and part.strip() == "let a = 1;"


def test_astro_frontmatter_is_typescript_and_client_scripts_count():
    text = '---\nimport H from "./H.astro";\nconst s = "<script>";\n---\n<H />\n<script>\n  import "./c";\n</script>\n'
    part, ts = script_part("P.astro", text)
    assert ts
    assert [ln.strip() for ln in part.splitlines() if ln.strip()] == [
        'import H from "./H.astro";', 'const s = "<script>";', 'import "./c";']


def test_frontmatter_only_in_astro_files():
    part, _ = script_part("P.vue", "---\nimport x from './x';\n---\n<template/>\n")
    assert not part.strip()


def test_style_part_and_src_attributes():
    assert style_part(VUE).strip() == ".p { color: red; }"
    text = ('<template src="./t.html"></template>\n<script lang="ts" src="./s.ts"></script>\n'
            '<!-- <style src="./gone.css"></style> -->\n<style src=\'./a.css\'></style>\n<img src="x.png">\n')
    assert src_refs(text) == ["./t.html", "./s.ts", "./a.css"]
