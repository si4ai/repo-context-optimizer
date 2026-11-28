"""Kotlin: the code contract, import edges and test rules.

Edges: `import a.b.C` and `import a.b.*` map like Java's, through the package
each .kt file declares; Java and Kotlin files see each other (rco.lang.jvm).
"""
from __future__ import annotations

from rco.lang.kotlin.edges import _kt, index
from rco.lang.kotlin.extract import KotlinExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:  # Gradle src/test, src/jvmTest, src/commonTest, and *Test names
    name, dirs = parts[-1], set(parts[:-1])
    return (name.removesuffix(".kt").endswith(("Test", "Tests", "IT", "TestCase", "Spec"))
            or any(d in ("test", "tests") or (d.endswith("Test") and d != "Test") for d in dirs))


LANGUAGE = Language(
    name="kotlin", exts=(".kt",), extractor=KotlinExtractor(), index=index, edges=_kt,
    is_test=is_test,
    build_files=("build.gradle.kts", "build.gradle", "settings.gradle.kts", "settings.gradle",
                 "gradle.properties", "libs.versions.toml", "pom.xml", "*.gradle.kts"),
    decls=(r"^[ \t]*(?:[\w@:]+[ \t]+)*fun[ \t]+(?:<[^>\n]*>[ \t]*)?(?:[\w<>?, ]+\.)?{n}\s*[(<]",
           r"^[ \t]*(?:[\w@:]+[ \t]+)*(?:class|interface|object|typealias|val|var)[ \t]+{n}\b"),
    fn_words={"kotlin": ""},
)
