"""The per-language interfaces and the Language spec (rco.lang.spec)."""
import dataclasses

import pytest

from rco.lang.spec import Language, default_calls, never
from rco.registry import LANGUAGES


def test_default_calls_reads_c_like_calls_and_turbofish():
    assert default_calls("a(1); b::<T>(2); c . d; e (3)") == {"a", "b", "e"}
    assert not never(["tests", "x.sh"])


def test_a_spec_is_frozen_and_every_language_fills_the_required_algorithms():
    lang = LANGUAGES[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        lang.name = "x"  # type: ignore[misc]
    for lang in LANGUAGES:
        assert isinstance(lang, Language) and lang.exts and all(e.startswith(".") for e in lang.exts)
        assert callable(lang.index) and callable(lang.is_test)
        assert (lang.edges is None) != (lang.byte_edges is None), lang.name
        if lang.dotted:  # names resolve by module path, not by declaration words
            assert lang.module_name and lang.module_index and lang.package_of, lang.name
            continue
        if not lang.decls:  # declares no functions (CSS): no call graph, no function word
            assert lang.calls("a(b)") == set() and not lang.fn_words, lang.name
            continue
        assert all("{n}" in d for d in lang.decls)
        assert lang.fn_words, lang.name


def test_exactly_one_language_is_dotted():
    assert [lang.name for lang in LANGUAGES if lang.dotted] == ["python"]
