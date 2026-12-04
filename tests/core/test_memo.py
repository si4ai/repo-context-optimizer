"""The per-run cache (rco.core.memo): cached only inside a scope."""
from rco.core import memo


def test_cached_computes_every_time_outside_a_scope_and_once_inside():
    calls = []

    def compute():
        calls.append(1)
        return len(calls)

    assert memo.cached("t", "k", compute) == 1 and memo.cached("t", "k", compute) == 2
    assert not memo.active()
    with memo.scope():
        with memo.scope():  # nested scopes share the outer cache
            assert memo.active()
            assert memo.cached("t", "k", compute) == 3
        assert memo.cached("t", "k", compute) == 3
        assert memo.cached("t", "other", compute) == 4
    assert not memo.active() and memo.cached("t", "k", compute) == 5


def test_has_and_store_are_noops_outside_a_scope_and_stick_inside():
    assert not memo.has("t", "k")
    memo.store("t", "k", 9)
    assert not memo.has("t", "k")
    with memo.scope():
        assert not memo.has("t", "k")
        memo.store("t", "k", 9)
        assert memo.has("t", "k") and memo.cached("t", "k", lambda: 0) == 9
    assert not memo.has("t", "k")


def test_count_is_the_size_of_a_table_and_zero_outside_a_scope():
    assert memo.count("t") == 0
    with memo.scope():
        assert memo.count("t") == 0
        memo.cached("t", 1, lambda: "a")
        memo.cached("t", 2, lambda: "b")
        memo.cached("t", 1, lambda: "c")
        assert memo.count("t") == 2 and memo.count("other") == 0
    assert memo.count("t") == 0
