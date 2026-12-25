"""Changed script names of Vue, Svelte and Astro components (rco.lang.sfc.select)."""
from rco.ci.js_nodes import _funcs
from rco.lang.sfc.select import changed, script_text

VUE = b'<template><p>{{ label(x) }}</p></template>\n<script>\nfunction label(x) { return x }\nexport function fmt(x) { return x }\n</script>\n'


def test_a_script_function_the_markup_does_not_reach_is_a_changed_name():
    names, whole = changed("a.vue", VUE, VUE.replace(b"return x }\n</script>", b"return x + 1 }\n</script>"), _funcs)
    assert names == {"fmt"} and whole is False


def test_a_script_function_the_markup_names_runs_whole():
    names, whole = changed("a.vue", VUE, VUE.replace(b"function label(x) { return x }", b"function label(x) { return x + 1 }"), _funcs)
    assert whole is True


def test_script_text_blanks_the_markup():
    assert "template" not in script_text("a.vue", VUE.decode())
    assert "function fmt" in script_text("a.vue", VUE.decode())
