"""content-addressed conform result cache."""
from rco.conform import cache as cache_mod


def test_disabled_cache_never_hits(tmp_path):
    cache = cache_mod.ResultCache(tmp_path / "c", enabled=False)
    cache.put("a", {"status": "pass"})
    assert cache.get("a") is None
    none = cache_mod.ResultCache(None)
    none.put("a", {"status": "pass"})
    assert none.get("a") is None


def test_corrupt_cache_entry_is_a_miss(tmp_path):
    d = tmp_path / "c"
    d.mkdir()
    (d / "a.json").write_text("{not json", encoding="utf-8")
    assert cache_mod.ResultCache(d).get("a") is None
