"""Import edges dispatch (rco.core.edges): manifests and facts come from each language spec."""
from rco.core.edges import MANIFEST_NAMES, MANIFEST_SUFFIXES, file_edges, is_manifest, repo_facts
from rco.registry import LANGUAGES


def test_manifests_are_the_union_of_every_language_spec():
    assert set(MANIFEST_NAMES) == {n for lang in LANGUAGES for n in lang.manifests}
    assert set(MANIFEST_SUFFIXES) == {s for lang in LANGUAGES for s in lang.manifest_suffixes}
    assert is_manifest("web/package.json") and is_manifest("src/App.csproj") and not is_manifest("a.py")


def test_python_edges_come_from_its_spec_unknown_files_have_none_and_none_import_themselves():
    files = {"a.py": b"import b\nimport a\n", "b.py": b"", "x.sh": b". ./x.sh\n", "notes.txt": b""}
    f = repo_facts(frozenset(files), files)
    assert file_edges("a.py", files["a.py"], f) == ("b.py",) and file_edges("notes.txt", b"", f) == ()
    assert file_edges("x.sh", files["x.sh"], f) == ()
