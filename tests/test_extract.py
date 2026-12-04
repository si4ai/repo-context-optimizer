"""The extractor list (rco.extract): every language's extractors plus SQL, sorted by name."""
from rco.core import redact
from rco.extract import EXTRACTORS, versions
from rco.registry import LANGUAGES


def test_every_language_extractor_and_sql_once_sorted_by_name():
    names = [e.name for e in EXTRACTORS]
    assert names == sorted(names) == ["c", "cli", "cobol", "csharp", "css", "docker", "go", "gocli", "graphql", "java", "javacli", "javahttp", "js", "kotlin", "kotlincli", "kotlinhttp", "php", "proto", "pyi", "python",
                                      "routes", "ruby", "rust", "rustcli", "sfc", "shell", "sql", "swift", "terraform"]
    for lang in LANGUAGES:
        for e in (lang.extractor, *lang.extractors):
            assert e.name in names, lang.name


def test_versions_pair_each_extractor_with_the_redaction_pass():
    got = versions()
    assert got == tuple(sorted(got))
    assert ("redact", redact.VERSION) in got and len(got) == len(EXTRACTORS) + 1
