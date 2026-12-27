"""tests for rco.concepts.scorer."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Sequence

import pytest

from rco.concepts.items import items_from_paths
from rco.concepts.scorer import (
    INSTALL_HINT,
    ConceptResult,
    ConceptScorer,
    packaged_config_path,
)
from rco.concepts.signals import RcoSignalAdapter
from rco.core import config as core_config
from rco.core.filters import FilterConfig


@dataclass(frozen=True)
class _FakeDecision:
    profile: str
    preset: str
    accepted_labels: tuple[str, ...]
    decisions: dict[str, str]
    gray_labels: tuple[str, ...] = ()
    escalated: bool = False
    verdict: Any | None = None


@dataclass(frozen=True)
class _FakePrediction:
    item_id: str
    scores: dict[str, float]
    by_profile: dict[str, _FakeDecision] = field(default_factory=dict)
    artifact_version: str = "v0001"


# fixed fake bands so the fakes behave like hc profile decisions:
# recall accepts >= 0.35 (gray 0.30..0.35 accepted by fallback), balanced >= 0.50,
# precision >= 0.70.
_FAKE_CUTOFF = {"recall": 0.35, "balanced": 0.50, "precision": 0.70}


def _fake_prediction(item_id: str, scores: dict[str, float]) -> _FakePrediction:
    by_profile = {}
    for profile, cutoff in _FAKE_CUTOFF.items():
        decisions = {k: ("accept" if scores[k] >= cutoff else "reject") for k in sorted(scores)}
        by_profile[profile] = _FakeDecision(
            profile=profile,
            preset=profile,
            accepted_labels=tuple(k for k, d in decisions.items() if d == "accept"),
            decisions=decisions,
        )
    return _FakePrediction(item_id=item_id, scores=dict(scores), by_profile=by_profile)


class _FakeDaemonClient:
    def __init__(self, scores_by_id: dict[str, dict[str, float]], *, fail: bool = False) -> None:
        self.scores_by_id = scores_by_id
        self.fail = fail
        self.calls: list[tuple[str, tuple[str, ...] | None, bool]] = []
        self.seen_text: list[str] = []

    def health(self) -> dict[str, Any]:
        if self.fail:
            raise ConnectionRefusedError("daemon offline")
        return {"status": "ok"}

    def classify(
        self,
        classifier_id: str,
        items: Sequence[Any],
        *,
        profiles: Sequence[str] | None = None,
        allow_judge: bool = True,
    ) -> list[_FakePrediction]:
        self.calls.append((classifier_id, tuple(profiles) if profiles else None, allow_judge))
        self.seen_text.extend(it.text for it in items)
        return [_fake_prediction(it.id, self.scores_by_id[it.id]) for it in items]


class _CountingAdapter(RcoSignalAdapter):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.adapt_calls = 0

    def adapt_items(self, items: Sequence[Any]) -> list[Any]:
        self.adapt_calls += 1
        return super().adapt_items(items)


class _FakeHead:
    name = "linear_logistic"


class _FakeCatalogHandle:
    artifact_version = "v0001"
    head = _FakeHead()

    def __init__(self, catalog: "_FakeCatalog", scores_by_id: dict[str, dict[str, float]]) -> None:
        self.catalog = catalog
        self.scores_by_id = scores_by_id
        self.calls: int = 0

    def predict(
        self,
        items: Sequence[Any],
        *,
        profiles: Sequence[str] | None = None,
        allow_judge: bool = True,
    ) -> list[_FakePrediction]:
        self.calls += 1
        adapter = self.catalog.adapters.get("rco_concepts")
        adapted = adapter.adapt_items(items) if adapter is not None else list(items)
        self.catalog.seen_text.extend(it.text for it in adapted)
        return [_fake_prediction(it.id, self.scores_by_id[it.id]) for it in items]


class _FakeCatalog:
    def __init__(self, scores_by_id: dict[str, dict[str, float]]) -> None:
        self.handle = _FakeCatalogHandle(self, scores_by_id)
        self.adapters: dict[str, Any] = {}
        self.seen_text: list[str] = []

    def set_feature_adapter(self, name: str, adapter: Any) -> None:
        self.adapters[name] = adapter

    def load(self, name: str) -> _FakeCatalogHandle:
        return self.handle


def test_core_import_does_not_require_hybrid_classifier():
    # importing rco.concepts never forces hybrid_classifier into sys.modules
    import rco.concepts  # noqa: F401
    assert hasattr(rco.concepts, "ConceptScorer")
    assert hasattr(rco.concepts, "RcoSignalAdapter")


def test_daemon_preferred_over_in_process():
    items = items_from_paths(["src/a.py", "src/b.py"])
    scores = {
        "src/a.py": {"auth": 0.60, "cli": 0.20},
        "src/b.py": {"auth": 0.36, "cli": 0.80},
    }
    daemon = _FakeDaemonClient(scores)
    catalog = _FakeCatalog(scores)
    scorer = ConceptScorer(daemon_client=daemon, catalog=catalog)

    results = scorer.score(items)
    assert len(results) == 2
    assert all(r.backend == "daemon" for r in results)
    assert all(r.preset == "recall" for r in results)
    assert results[0].accepted_labels == ("auth",)
    assert results[1].accepted_labels == ("auth", "cli")
    assert catalog.handle.calls == 0
    assert daemon.calls == [("rco_concepts", ("recall",), False)]


def test_daemon_failure_falls_back_to_in_process():
    items = items_from_paths(["src/a.py"])
    scores = {"src/a.py": {"auth": 0.55, "sql": 0.10}}
    daemon = _FakeDaemonClient(scores, fail=True)
    catalog = _FakeCatalog(scores)
    adapter = RcoSignalAdapter({"src/a.py": b"def login(): pass\n"})
    scorer = ConceptScorer(daemon_client=daemon, catalog=catalog, signal_adapter=adapter)

    results = scorer.score(items)
    assert len(results) == 1
    assert results[0].backend == "in_process"
    assert results[0].accepted_labels == ("auth",)
    assert "fell back to in-process" in results[0].note
    assert catalog.adapters["rco_concepts"] is adapter
    assert catalog.handle.calls == 1
    assert results[0].stack == "linear"


def test_in_process_adapter_runs_once_and_sees_raw_items():
    files = {"src/a.py": b"def login(): pass\n"}
    items = items_from_paths(["src/a.py"])
    adapter = _CountingAdapter(files)
    catalog = _FakeCatalog({"src/a.py": {"auth": 0.55}})
    scorer = ConceptScorer(catalog=catalog, signal_adapter=adapter)

    scorer.score(items)
    assert adapter.adapt_calls == 1
    assert catalog.seen_text == [adapter.to_text(items[0])]
    assert "symbols=login" in catalog.seen_text[0]


def test_daemon_receives_text_rendered_once():
    files = {"src/a.py": b"def login(): pass\n"}
    items = items_from_paths(["src/a.py"])
    adapter = RcoSignalAdapter(files)
    daemon = _FakeDaemonClient({"src/a.py": {"auth": 0.55}})
    ConceptScorer(daemon_client=daemon, signal_adapter=adapter).score(items)
    rendered = adapter.to_text(items[0])
    assert daemon.seen_text == [rendered]
    assert rendered.count("paths=src/a.py") == 1


def test_missing_hybrid_classifier_extra_returns_clean_fallback(monkeypatch):
    monkeypatch.setattr("rco.concepts.scorer._import_hc", lambda: None)
    items = items_from_paths(["src/a.py"])
    scorer = ConceptScorer()

    results = scorer.score(items)
    assert len(results) == 1
    res = results[0]
    assert isinstance(res, ConceptResult)
    assert res.backend == "unavailable"
    assert res.accepted_labels == ()
    assert res.scores == {}
    assert res.note == INSTALL_HINT


def test_profile_selection_follows_concepts_preset():
    scores = {"src/a.py": {"auth": 0.65, "cli": 0.40}}
    scorer = ConceptScorer(catalog=_FakeCatalog(scores))
    items = items_from_paths(["src/a.py"])
    recall = scorer.score(items, filter_config=FilterConfig(preset="recall"))
    balanced = scorer.score(items, filter_config=FilterConfig(preset="balanced"))
    precision = scorer.score(items, filter_config=FilterConfig(preset="precision"))
    assert recall[0].accepted_labels == ("auth", "cli")
    assert balanced[0].accepted_labels == ("auth",)
    assert precision[0].accepted_labels == ()
    # profile ordering: recall accepts a superset of balanced, which is a superset of precision
    assert set(precision[0].accepted_labels) <= set(balanced[0].accepted_labels) <= set(recall[0].accepted_labels)


def test_override_cutoff_accepts_a_score_equal_to_the_cutoff():
    """boundary: an explicit rco cutoff accepts score >= cutoff, so a score equal to the
    cutoff is accepted and a score just below it is rejected."""
    scores = {"src/a.py": {"auth": 0.5, "cli": 0.4999, "db": 0.25, "web": 0.2501}}
    scorer = ConceptScorer(catalog=_FakeCatalog(scores))
    items = items_from_paths(["src/a.py"])

    glob = scorer.score(items, filter_config=FilterConfig(threshold=0.5))
    assert glob[0].decisions == {"auth": "accept", "cli": "reject", "db": "reject", "web": "reject"}
    assert glob[0].accepted_labels == ("auth",)

    per_class = scorer.score(
        items,
        filter_config=FilterConfig(threshold=0.9, overrides={"db": 0.25, "web": 0.25}),
    )
    assert per_class[0].decisions["db"] == "accept"
    assert per_class[0].decisions["web"] == "accept"
    assert per_class[0].decisions["auth"] == "reject"


def test_toml_concepts_threshold_override_replaces_hc_band():
    toml_text = """
[filters]
preset = "precision"

[concepts]
preset = "recall"

[concepts.thresholds]
auth = 0.80
"""
    cfg = core_config.parse(toml_text, None)
    scores = {"src/a.py": {"auth": 0.65, "cli": 0.40}}
    scorer = ConceptScorer.from_rco_config(cfg)
    scorer.catalog = _FakeCatalog(scores)

    results = scorer.score(items_from_paths(["src/a.py"]))
    assert results[0].preset == "recall"
    assert results[0].decisions == {"auth": "reject", "cli": "accept"}
    assert results[0].accepted_labels == ("cli",)
    assert "override replaced the hc profile band" in results[0].note

    # call-site FilterConfig override takes highest precedence over rco.toml;
    # a bare preset selects the hc profile instead of re-thresholding
    precision_res = scorer.score(
        items_from_paths(["src/a.py"]),
        filter_config=FilterConfig(preset="precision"),
    )
    assert precision_res[0].preset == "precision"
    assert precision_res[0].accepted_labels == ()
    assert precision_res[0].note == ""


def test_prediction_without_requested_profile_is_self_correcting():
    from rco.core.output import UsageError

    @dataclass(frozen=True)
    class _NoProfiles:
        item_id: str
        scores: dict[str, float]

    class _Catalog(_FakeCatalog):
        def load(self, name: str) -> Any:
            handle = super().load(name)

            class _H:
                artifact_version = "v0001"
                head = _FakeHead()

                def predict(self, items, *, profiles=None, allow_judge=True):
                    return [_NoProfiles(it.id, {"auth": 0.9}) for it in items]

            return _H()

    scorer = ConceptScorer(catalog=_Catalog({}))
    with pytest.raises(UsageError, match="no profile 'recall'.*available: none"):
        scorer.score(items_from_paths(["src/a.py"]))


def test_stack_argument_removed_from_contract():
    with pytest.raises(TypeError):
        ConceptScorer(stack="linear")  # type: ignore[call-arg]


def test_packaged_config_ships_profiles_and_recall_default():
    path = packaged_config_path()
    assert path.is_file()
    text = path.read_text(encoding="ascii")
    assert 'default_profile = "recall"' in text
    for profile in ("recall", "balanced", "precision"):
        assert f"[presets.{profile}]" in text
    assert "precision-vs-recall tradeoff" in text


@pytest.mark.parametrize("workers", [1, 4, 8])
def test_scorer_deterministic_across_worker_counts(workers: int):
    files = {
        "src/a.py": b"def alpha(): pass\n",
        "src/b.py": b"def beta(): pass\n",
        "src/c.py": b"def gamma(): pass\n",
    }
    scores = {
        "src/a.py": {"api": 0.72, "cli": 0.21},
        "src/b.py": {"api": 0.35, "cli": 0.50},
        "src/c.py": {"api": 0.10, "cli": 0.90},
    }
    items = items_from_paths(list(files))
    adapter = RcoSignalAdapter(files)
    scorer = ConceptScorer(catalog=_FakeCatalog(scores), signal_adapter=adapter)
    baseline = scorer.score(items)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        runs = list(pool.map(lambda _: scorer.score(items), range(workers)))
    assert all(r == baseline for r in runs)


def test_optional_hybrid_classifier_protocol_conformance():
    try:
        from hybrid_classifier.features import FeatureAdapter, SignalProvider
        from hybrid_classifier.models import Item
    except ImportError:
        pytest.skip("hybrid-classifier extra not installed in this environment")

    adapter = RcoSignalAdapter({"src/a.py": b"def run(): return 1\n"})
    assert isinstance(adapter, FeatureAdapter)
    assert isinstance(adapter, SignalProvider)
    hc_item = Item(id="src/a.py", text="", metadata={"path": "src/a.py"})
    adapted = adapter.adapt_items([hc_item])
    assert isinstance(adapted[0], Item)
    assert "run" in adapted[0].text
    twice = adapter.adapt_items(adapted)
    assert twice[0].text == adapted[0].text
