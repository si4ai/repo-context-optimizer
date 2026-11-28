"""The Python spec (rco.lang.python.LANGUAGE): pytest's test files, build files, extractors."""
from rco.ci.affected import BUILD_FILES, is_code, is_test
from rco.lang.python import LANGUAGE
from rco.registry import lang_of, pick


def test_python_is_a_registry_language_read_by_dotted_module_path():
    assert pick("python") is LANGUAGE and lang_of("src/pkg/a.py") == "python"
    assert LANGUAGE.dotted and LANGUAGE.byte_edges is not None and LANGUAGE.edges is None
    assert LANGUAGE.module_name("src/pkg/a.py") == "pkg.a"
    assert [e.name for e in (LANGUAGE.extractor, *LANGUAGE.extractors)] == ["python", "cli", "routes"]


def test_tests_follow_pytest_default_python_files():
    for path in ("tests/test_a.py", "a_test.py", "pkg/test_b.py"):
        assert is_test(path) and is_code(path), path
    for path in ("tests/helper.py", "conftest.py", "testing.py", "test_a.pyc"):
        assert not is_test(path), path


def test_build_files_come_from_the_spec():
    assert BUILD_FILES["python"] == LANGUAGE.build_files
    assert "pyproject.toml" in LANGUAGE.build_files and "requirements*.txt" in LANGUAGE.build_files
    assert LANGUAGE.side_files == ("pyproject.toml",)
