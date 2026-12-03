"""Vue, Svelte and Astro single-file components (card 1426): blocks.py, extract.py and edges.py. The LANGUAGE spec is in rco.registry.

Files: `.vue`, `.svelte` and `.astro`. The JS/TS engine reads the script
part of each file: every `<script>` block (Vue `<script setup>`, Svelte
`<script module>` / `context="module"`, Astro client scripts), plus an Astro
file's `---` frontmatter. Everything else in the file is blanked to spaces
first, so offsets and line numbers stay those of the file. Markup and
template expressions are not read; a file with no script block still shows
by path.

Edges: the JS/TS rule (rco.lang.js.edges) on the script part, so relative
specifiers and workspace package names resolve as they do from a `.ts`
file; plus each `src="..."` of a `<script>`, `<style>` or `<template>`
block, and the CSS rule (rco.lang.css.edges) on each `<style>` block. A
`.js` or `.ts` file that imports `./Button.vue` already reaches it through
the JS/TS rule. Path aliases (`@/`, SvelteKit's `$lib`, tsconfig `paths`)
resolve nowhere, as from a `.ts` file.

Contract: the exported names of the script part (a Svelte `export let` is
a prop, so is listed), and one `component` node named after the file stem
whose fields are its props and events: Vue `defineProps` / `defineEmits`
(runtime object or array, inline type literal, or a local interface or
type), `withDefaults(defineProps<...>())` and the options API `props` /
`emits`; Svelte 5 `$props()` destructuring or its local type, Svelte 4
`export let` and `createEventDispatcher<{...}>`; Astro `interface Props` /
`type Props` and `Astro.props` destructuring. Props given by an imported
name (`props: buttonProps`) are not followed.

Tests: a component is never a test file; its tests are `.test.*` / `.spec.*`
JS/TS files and reach it by import. Changing `svelte.config.*`,
`astro.config.*` or `vue.config.*` selects every test (build files).
Environment: the JS/TS row (`node --version`, the lock files); a component
adds nothing of its own to the digest.
"""
