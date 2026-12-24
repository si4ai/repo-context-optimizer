"""tests for rco.concepts.items."""
from __future__ import annotations

import pytest

from rco.concepts.items import ConceptItem, items_from_modules, items_from_paths
from rco.core.model import Module


def test_concept_item_normalizes_and_hashes_deterministically():
    a = ConceptItem(id="mod:auth", kind="module", paths=("src\\b.py", "src/a.py", "src/a.py"))
    b = ConceptItem(id="mod:auth", kind="module", paths=("src/a.py", "src/b.py"))
    assert a.paths == ("src/a.py", "src/b.py")
    assert a.member_paths() == ("src/a.py", "src/b.py")
    assert a.content_sha == b.content_sha
    assert len(a.content_sha) == 64


def test_concept_item_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        ConceptItem(id="", kind="file", paths=("a.py",))
    with pytest.raises(ValueError):
        ConceptItem(id="a.py", kind="package", paths=("a.py",))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ConceptItem(id="a.py", kind="file", paths=())


def test_items_from_paths_sorted_and_uses_blobs():
    items = items_from_paths(
        ["pkg/z.py", "pkg/a.py", "pkg/a.py"],
        blobs={"pkg/a.py": "sha_a", "pkg/z.py": "sha_z"},
    )
    assert [it.id for it in items] == ["pkg/a.py", "pkg/z.py"]
    assert items[0].kind == "file"
    assert items[0].content_sha == "sha_a"
    assert items[1].content_sha == "sha_z"


def test_items_from_modules_sorted_and_skips_empty():
    mods = [
        Module(id="b_mod", files=("b/two.py", "b/one.py")),
        Module(id="empty", files=()),
        Module(id="a_mod", files=("a/main.py",)),
    ]
    items = items_from_modules(
        mods,
        blobs={"a/main.py": "111", "b/one.py": "222", "b/two.py": "333"},
    )
    assert [it.id for it in items] == ["a_mod", "b_mod"]
    assert items[0].kind == "module"
    assert items[1].paths == ("b/one.py", "b/two.py")
    assert len(items[1].content_sha) == 64
