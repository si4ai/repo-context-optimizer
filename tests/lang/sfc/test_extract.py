"""Single-file component contract (rco.lang.sfc.extract), card 1426: exports, props and events."""
from rco.core.model import Kind, SourceFile
from rco.core.render import _lines
from rco.lang.sfc.extract import SfcExtractor


def _tree(path, text):
    out: list[str] = []
    for n in SfcExtractor().extract(SourceFile(path, "", text.encode())):
        _lines(n, 0, out)
    return out


def _component(path, text):
    mod = SfcExtractor().extract(SourceFile(path, "", text.encode()))[0]
    comp = next(c for c in mod.children if c.kind is Kind.CLASS)
    props = [(c.name, c.sig) for c in comp.children if dict(c.attrs)["role"] == "prop"]
    events = [c.name for c in comp.children if dict(c.attrs)["role"] == "event"]
    return comp.sig, props, events


def test_vue_script_setup_type_literal_and_call_signature_emits():
    text = ('<script setup lang="ts">\nconst props = withDefaults(defineProps<{\n  size?: "sm" | "lg";\n'
            '  label: string\n}>(), { size: "sm" });\n'
            'const emit = defineEmits<{\n  (e: "change", id: number): void\n  (e: "update:modelValue", v: string): void\n}>();\n'
            "</script>\n<template><b>{{ label }}</b></template>\n")
    assert _component("ui/Button.vue", text) == ("", [("label", "string"), ("size", '"sm" | "lg"')],
                                                  ["change", "update:modelValue"])


def test_vue_local_interface_and_named_tuple_emits():
    text = ('<script setup lang="ts">\ninterface Props { title: string; count?: number }\n'
            "defineProps<Props>();\ndefineEmits<{ close: []; pick: [id: number] }>();\n</script>\n")
    assert _component("Card.vue", text) == ("", [("count", "number"), ("title", "string")], ["close", "pick"])


def test_vue_runtime_and_options_api():
    setup = ('<script setup>\ndefineProps({ msg: String, level: { type: Number, default: 1 } });\n'
             'defineEmits(["save", "cancel"]);\n</script>\n')
    assert _component("A.vue", setup) == ("", [("level", "{ type: Number, default: 1 }"), ("msg", "String")],
                                          ["cancel", "save"])
    options = ('<script>\nexport default {\n  props: ["value", "disabled"],\n  emits: { input: null },\n};\n'
               "</script>\n")
    assert _component("B.vue", options) == ("", [("disabled", ""), ("value", "")], ["input"])


def test_props_from_another_file_are_named_not_followed():
    text = ('<script lang="ts" setup>\nimport { buttonEmits } from "./button";\nimport type { ButtonProps } from "./button";\n'
            "const props = withDefaults(defineProps<ButtonProps>(), {});\nconst emit = defineEmits(buttonEmits);\n"
            "</script>\n")
    assert _component("button.vue", text) == ("props ButtonProps, emits buttonEmits", [], [])


def test_svelte_runes_props_and_legacy_export_let():
    runes = ('<script lang="ts">\n  type Props = { n: number; tone?: string };\n'
             "  let { n, tone = 'info', ...rest }: Props = $props();\n</script>\n<span>{n}</span>\n")
    assert _component("Badge.svelte", runes) == ("", [("n", "number"), ("tone", "string")], [])
    legacy = ("<script>\n  import { createEventDispatcher } from 'svelte';\n  export let title = 'card';\n"
              "  const dispatch = createEventDispatcher();\n  dispatch('open');\n</script>\n")
    assert _component("Card.svelte", legacy) == ("", [("title", "")], ["open"])


def test_svelte_typed_dispatcher_and_module_exports():
    text = ('<script context="module" lang="ts">\n  export const VERSION = "1";\n'
            "  export function make(): string { return VERSION; }\n</script>\n"
            '<script lang="ts">\n  const dispatch = createEventDispatcher<{ select: string; clear: null }>();\n'
            "</script>\n")
    assert _component("List.svelte", text)[2] == ["clear", "select"]
    tree = _tree("List.svelte", text)
    assert tree[0] == "module List.svelte (svelte)"
    assert "  function make(): string" in tree and '  VERSION = "1"' in tree


def test_astro_props_interface_and_destructuring():
    text = ('---\nimport { greet } from "./greet";\ninterface Props {\n  name: string;\n  loud?: boolean;\n}\n'
            "const { name, loud = false } = Astro.props;\n---\n<p>{greet(name)}</p>\n")
    assert _component("Hello.astro", text) == ("", [("loud", "boolean"), ("name", "string")], [])


def test_markup_only_file_shows_by_path():
    assert _tree("Plain.vue", "<template><p>it's here</p></template>\n") == ["module Plain.vue (vue)"]


def _members(path, text):
    mod = SfcExtractor().extract(SourceFile(path, "", text.encode()))[0]
    return mod, [c for c in mod.children if c.kind is not Kind.CLASS], next(c for c in mod.children if c.kind is Kind.CLASS)


def test_vue_component_and_prop_docs_and_script_block_function_docs():
    text = ('<script setup lang="ts">\n/** The row component. */\nimport Item from "./Item.vue";\n'
            'defineProps<{\n  /** The row label. */\n  label: string\n  size?: number\n}>()\n'
            '/** Count rows. */\nexport function count(rows: string[]): number { return rows.length }\n</script>\n')
    mod, rest, comp = _members("ui/Row.vue", text)
    assert mod.doc == comp.doc == "The row component."
    assert [(c.name, c.sig, c.doc) for c in comp.children] == [("label", "string", "The row label."), ("size", "number", "")]
    assert [(n.name, n.sig, n.doc) for n in rest if n.kind is Kind.FUNCTION] == [
        ("count", "(rows: string[]): number", "Count rows.")]


def test_svelte_export_let_and_astro_props_docs():
    svelte = '<script>\n  /** The text shown. */\n  export let text = "";\n  export let plain;\n</script>\n'
    _, _, comp = _members("Box.svelte", svelte)
    assert [(c.name, c.doc) for c in comp.children] == [("plain", ""), ("text", "The text shown.")]
    astro = '---\n/** The card. */\ninterface Props {\n  /** Title text. */\n  title: string\n}\nconst { title } = Astro.props\n---\n<h1>{title}</h1>\n'
    mod, _, comp = _members("Card.astro", astro)
    assert comp.doc == "The card." and [(c.name, c.doc) for c in comp.children] == [("title", "Title text.")]
