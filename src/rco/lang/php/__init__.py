"""PHP: the code contract, import edges and test rules.

Edges: `use A\\B\\C;` (also group, `function` and `const` uses, aliases) and a
name the file writes in its own namespace map through composer.json autoload
psr-4 and autoload-dev (the longest matching prefix, every composer.json of
the repo, relative to its own folder) to a file; a class no prefix finds is
looked up by the namespace and name its file declares, which also covers
classmap directories. `require` and `include` with a literal path map
directly; a dynamic path adds no edge.
"""
from __future__ import annotations

from rco.lang.php.edges import _php, index
from rco.lang.php.extract import PhpExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:  # PHPUnit: tests/ or *Test.php
    name, dirs = parts[-1], set(parts[:-1])
    return name.removesuffix(".php").endswith(("Test", "Tests", "TestCase")) or "tests" in dirs or "test" in dirs


LANGUAGE = Language(
    name="php", exts=(".php",), extractor=PhpExtractor(), index=index, edges=_php,
    manifests=("composer.json",), is_test=is_test,
    build_files=("composer.json", "composer.lock", "phpunit.xml", "phpunit.xml.dist", "phpunit.dist.xml"),
    decls=(r"^[ \t]*(?:[a-z]+[ \t]+)*function[ \t]+&?[ \t]*{n}[ \t]*\(",
           r"^[ \t]*(?:[a-z]+[ \t]+)*(?:class|interface|trait|enum)[ \t]+{n}\b"),
    fn_words={"php": ""},
)
