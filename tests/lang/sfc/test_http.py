"""tests for vue, svelte and astro script-block http route extraction."""
from rco.core.model import SourceFile
from rco.lang.sfc.http import SfcHttpExtractor


def _read(text: str, path: str = "src/Server.vue"):
    return SfcHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def test_extracts_express_route_from_script_block():
    src = '''<script lang="ts">
import express from "express";
const app = express();
app.get("/api/health", (req, res) => res.send("ok"));
</script>
<template><div/></template>
'''
    nodes = _read(src)
    assert any(n.kind == "route" and "/api/health" in n.name for n in nodes)


def test_returns_empty_without_routes():
    assert _read("<script>export let x = 1;</script>\n", "src/Plain.svelte") == []
