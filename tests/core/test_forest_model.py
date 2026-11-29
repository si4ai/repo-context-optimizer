"""Forest and pack types (rco.core.forest_model): staleness, hashes, token counts."""
from rco.core import forest_model as fm


def test_prose_is_stale_only_for_another_tree_hash():
    p = fm.Prose("text", fm.ProseSource.MINED, "sha256:a")
    assert not fm.is_stale(None, "sha256:b") and not fm.is_stale(p, "sha256:a") and fm.is_stale(p, "sha256:b")
    assert fm.prose_from_obj(fm.prose_to_obj(p)) == p


def test_forest_hash_ignores_edge_order_and_duplicates():
    assert fm.forest_hash("sha256:t", ("b", "a", "a")) == fm.forest_hash("sha256:t", ("a", "b"))
    assert fm.forest_hash("sha256:t", ("a",)) != fm.forest_hash("sha256:u", ("a",))


def test_token_estimate_is_zero_for_empty_text_and_grows_with_it():
    assert fm.estimate_tokens("") == 0
    assert 0 < fm.estimate_tokens("def f(): pass") < fm.estimate_tokens("def f(): pass\n" * 20)
    assert fm.token_method() in ("tiktoken o200k_base", "characters / 3.5")
