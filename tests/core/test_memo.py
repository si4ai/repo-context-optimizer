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
