"""tests for vue, svelte and astro script-block cli extraction."""
from rco.core.model import SourceFile
from rco.lang.sfc.cli import SfcCliExtractor


def _read(text: str, path: str = "src/App.vue"):
    return SfcCliExtractor().extract(SourceFile(path, "b", text.encode()))


def test_extracts_commander_from_script_block():
    src = '''<template><div/></template>
<script lang="ts">
import { program } from "commander";
program.command("build").option("--minify", "minify output");
</script>
'''
    nodes = _read(src)
    all_nodes = nodes + [c for n in nodes for c in n.children]
    kinds = {(n.kind, n.name) for n in all_nodes}
    assert ("command", "build") in kinds
    assert ("flag", "--minify") in kinds


def test_returns_empty_without_script_block():
    assert _read("<template><div/></template>\n", "src/Empty.vue") == []
