"""The algorithm registry (rco.registry): keyed by repo type and language, deterministic."""
import pytest

from rco import registry
from rco.lang.spec import Language


def test_every_language_has_one_entry_for_the_any_repo_type_and_sorted_names():
    names = [lang.name for lang in registry.LANGUAGES]
    assert names == sorted(names) == ["c", "cobol", "csharp", "css", "docker", "go", "graphql", "java", "js", "kotlin", "php",
                                      "proto", "pyi", "python", "ruby", "rust", "sfc", "sh", "sql", "swift", "terraform"]
    for lang in registry.LANGUAGES:
        assert registry.pick(lang.name) is lang
        assert registry.pick(lang.name, registry.ANY) is lang


def test_an_unknown_repo_type_falls_back_to_any_and_an_unknown_language_raises():
    assert registry.pick("go", "monorepo") is registry.pick("go")
    with pytest.raises(KeyError):
        registry.pick("fortran")


def test_lang_of_is_by_suffix_and_every_suffix_has_one_language():
    exts = [e for lang in registry.LANGUAGES for e in lang.exts]
    assert len(exts) == len(set(exts)) == len(registry.LANG_OF)
    assert registry.lang_of("a/b.kt") == "kotlin" and registry.lang_of("a/b.py") == "python"
    assert registry.lang_of("Makefile") == ""


def test_repo_type_reads_only_repo_content_and_is_any_today():
    assert registry.repo_type() == registry.ANY
    assert registry.repo_type(["go.mod", "web/package.json"]) == registry.ANY


def test_each_spec_is_a_language_from_its_own_package():
    for lang in registry.LANGUAGES:
        assert isinstance(lang, Language)
        assert type(lang.extractor).__module__ == f"rco.lang.{lang.name}.extract"


def test_the_dotted_language_helpers_read_the_python_spec():
    assert registry.DOTTED is registry.pick("python")
    assert registry.is_dotted("a/b.py") and not registry.is_dotted("a/b.go")
    assert registry.dotted_index(["src/pkg/__init__.py", "src/pkg/a.py", "a.go"]) == {
        "pkg": "src/pkg/__init__.py", "pkg.a": "src/pkg/a.py"}
    assert registry.package_of("src/pkg/a.py") == ["pkg"]
    assert registry.drop_dotted_ext("pkg.a.py") == "pkg.a" and registry.drop_dotted_ext("a.go") == "a.go"


def test_nocase_side_files_and_entry_points():
    assert registry.nocase("x/Run.PS1") and registry.nocase("m.psm1") and not registry.nocase("a.sh")
    assert registry.side_file("pyproject.toml") and not registry.side_file("x/pyproject.toml")
    src = {"pyproject.toml": b'[project.scripts]\ntool = "pkg.cli:main"\n',
           "src/pkg/cli.py": b"", "src/pkg/__main__.py": b""}
    owner = {"src/pkg/cli.py": "src/pkg", "src/pkg/__main__.py": "src/pkg"}
    assert registry.entry_points(sorted(owner), src, owner) == {"src/pkg": {"tool", "__main__"}}
