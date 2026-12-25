"""rco suspects lists Go plugin.Open and Rust libloading dynamic loads (recall-biased)."""
import pytest

from rco.ci import suspects


def _fired(path: str, text: str) -> set[str]:
    return {h.rule for h in suspects.scan_text(path, text, False)}


@pytest.mark.parametrize("path,line", [
    ("a.go", 'p, err := plugin.Open("./plugin.so")\n'),
    ("a.go", "p, err := plugin.Open(path)\n"),
    ("a.rs", 'let lib = unsafe { libloading::Library::new("libx.so")? };\n'),
    ("a.rs", "let lib = libloading::os::unix::Library::new(path)?;\n"),
    ("a.rs", "let lib = Library::new(path)?;\n"),
])
def test_native_dynamic_load_is_listed(path, line):
    assert "dyn-import" in _fired(path, line)


@pytest.mark.parametrize("path,line", [
    ("a.go", "plugin.opener(path)\n"),
    ("a.rs", "let b = Builder::new();\n"),
    ("a.rs", "let x = myLibrary::new();\n"),
])
def test_similar_names_are_not_listed(path, line):
    assert "dyn-import" not in _fired(path, line)
