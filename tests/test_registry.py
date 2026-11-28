"""The algorithm registry (rco.registry): keyed by repo type and language, deterministic."""
import pytest

from rco import registry
from rco.lang.spec import Language


def test_every_language_has_one_entry_for_the_any_repo_type_and_sorted_names():
    names = [lang.name for lang in registry.LANGUAGES]
    assert names == sorted(names) == ["csharp", "go", "java", "js", "kotlin", "php", "rust", "sh"]
    for lang in registry.LANGUAGES:
        assert registry.pick(lang.name) is lang
        assert registry.pick(lang.name, registry.ANY) is lang


def test_an_unknown_repo_type_falls_back_to_any_and_an_unknown_language_raises():
    assert registry.pick("go", "monorepo") is registry.pick("go")
    with pytest.raises(KeyError):
        registry.pick("cobol")


def test_lang_of_is_by_suffix_and_every_suffix_has_one_language():
    exts = [e for lang in registry.LANGUAGES for e in lang.exts]
    assert len(exts) == len(set(exts)) == len(registry.LANG_OF)
    assert registry.lang_of("a/b.kt") == "kotlin" and registry.lang_of("a/b.py") == ""
    assert registry.lang_of("Makefile") == ""


def test_repo_type_reads_only_repo_content_and_is_any_today():
    assert registry.repo_type() == registry.ANY
    assert registry.repo_type(["go.mod", "web/package.json"]) == registry.ANY


def test_each_spec_is_a_language_from_its_own_package():
    for lang in registry.LANGUAGES:
        assert isinstance(lang, Language)
        assert type(lang.extractor).__module__ == f"rco.lang.{lang.name}.extract"
