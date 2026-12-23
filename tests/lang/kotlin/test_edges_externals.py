"""External imports of one Kotlin file (rco.lang.kotlin.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_kotlin_externals_are_the_package_heads_the_repo_does_not_declare():
    files = {"src/Util.kt": "package com.acme\nclass Util\n",
             "src/App.kt": ("package com.acme\nimport kotlinx.coroutines.flow.Flow\nimport com.acme.Util\n"
                            "import io.ktor.server.application.*\nclass App\n")}
    assert _ext(files, "src/App.kt") == ("io.ktor.server", "kotlinx.coroutines")
