"""External imports of one Java file (rco.lang.java.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_java_externals_are_the_package_heads_the_repo_does_not_declare():
    files = {"src/main/java/com/acme/Util.java": "package com.acme;\npublic class Util {}\n",
             "src/main/java/com/acme/App.java": (
                 "package com.acme;\nimport com.acme.Util;\nimport java.util.List;\nimport io.jsonwebtoken.Jwts;\n"
                 "import org.springframework.web.bind.annotation.GetMapping;\n"
                 "import static org.junit.Assert.assertEquals;\nimport com.google.common.collect.*;\n"
                 "// import hidden.Gone;\nclass App {}\n")}
    assert _ext(files, "src/main/java/com/acme/App.java") == (
        "com.google.common", "io.jsonwebtoken", "java.util", "org.junit", "org.springframework.web")
