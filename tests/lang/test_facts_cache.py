"""Per-file index facts are kept per machine by the file's text (card 1373): same facts, no second scan."""
import pytest

from rco.core import memo
from rco.lang import engine
from rco.lang.csharp import edges as cs
from rco.lang.java import edges as java
from rco.lang.kotlin import edges as kt
from rco.lang.php import edges as php
from rco.lang.ruby import edges as rb
from rco.store.facts import cached_facts, scope as facts_scope

SAMPLES = [
    (php._php_file_facts, "<?php\nnamespace App\\Http;\nuse App\\Models\\{User, Post as P};\nclass A {}\nfunction f() {}\nrequire __DIR__.'/x.php';\n"),
    (rb._rb_file_facts, "require 'a/b'\nmodule M\n  class C\n    K = 1\n    def f; N::O; end\n  end\nend\n"),
    (cs._cs_file_facts, "using System;\nglobal using Foo.Bar;\nnamespace A.B { class C {} struct D {} }\n"),
    (kt._kt_file_facts, "package a.b\nimport x.y.Z\nclass K\nfun top() {}\n"),
    (java._java_package, "package a.b.c;\nimport x.Y;\nclass K {}\n"),
]


@pytest.mark.parametrize("fn,text", SAMPLES, ids=lambda v: getattr(v, "__name__", "src"))
def test_the_second_run_reads_the_facts_and_scans_nothing(fn, text, monkeypatch):
    with memo.scope():
        fresh = fn(text)
    with facts_scope(), memo.scope():
        first = fn(text)
    scans: list[int] = []
    real = engine._scan_ruby if fn is rb._rb_file_facts else engine._scan
    name = "_scan_ruby" if fn is rb._rb_file_facts else "_scan"
    monkeypatch.setattr(engine, name, lambda *a, **k: (scans.append(1), real(*a, **k))[1])
    with facts_scope(), memo.scope():
        second = fn(text)
    assert first == fresh == second
    assert scans == []


def test_a_stored_list_comes_back_as_a_tuple():
    value = (("a", ("b", True)), "c", 3)
    with facts_scope():
        assert cached_facts("probe", "x", lambda: value) == value
        assert cached_facts("probe", "x", lambda: pytest.fail("computed again")) == value


def test_another_text_is_another_fact():
    with facts_scope():
        assert cached_facts("probe", "one", lambda: ("1",)) == ("1",)
        assert cached_facts("probe", "two", lambda: ("2",)) == ("2",)
