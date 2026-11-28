"""Java: the code contract, import edges and test rules.

Edges: `import a.b.C;` (and `import static a.b.C.m;`, nested `a.b.C.D`) maps
to the file whose path ends in a/b/C.java, under whatever source root the
repo uses (src/main/java, src/, a Maven or Gradle module). The importer's own
`package` line says which root it sits in, and a match under that root wins;
otherwise the nearest one. `import a.b.*;` maps to the files of that package
the importer names. A same-package class the importer names needs no import
and still counts.
"""
from __future__ import annotations

from rco.lang.java.edges import _java, index
from rco.lang.java.extract import JavaExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:  # Maven/Gradle src/test/java, and the usual *Test class names
    name, dirs = parts[-1], set(parts[:-1])
    return (name.removesuffix(".java").endswith(("Test", "Tests", "IT", "TestCase"))
            or name.startswith("Test") or "test" in dirs or "tests" in dirs)


LANGUAGE = Language(
    name="java", exts=(".java",), extractor=JavaExtractor(), index=index, edges=_java,
    is_test=is_test,
    build_files=("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
                 "settings.gradle.kts", "gradle.properties", "libs.versions.toml", "*.gradle",
                 "*.gradle.kts"),
    # modifiers and a return type are space-free tokens: no backtracking on blanked comments
    decls=(r"^[ \t]*(?:(?!return\b|new\b|else\b|throw\b|case\b|yield\b)[^\s(){};=]+[ \t]+)+{n}\s*\(",),
    fn_words={"java": ""},
)
