"""External imports of one SFC file (rco.lang.sfc.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_sfc_externals_come_from_the_script_block():
    files = {"package.json": "{}", "src/App.vue": ('<script>\nimport axios from "axios";\nimport Local from "./Local.vue";\n'
                                                  '</script>\n<template><div/></template>\n'),
             "src/Local.vue": "<template><i/></template>\n"}
    assert _ext(files, "src/App.vue") == ("axios",)
