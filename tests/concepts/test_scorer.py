"""tests for rco.concepts.scorer."""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Sequence

import pytest

from rco.concepts.items import items_from_paths
from rco.concepts.scorer import (
    DEFAULT_STACK,
    INSTALL_HINT,
    ConceptResult,
    ConceptScorer,
)
from rco.concepts.signals import RcoSignalAdapter
from rco.core import config as core_config
from rco.core.filters import FilterConfig
from rco.core.output import UsageError


@dataclass(frozen=True)
class _FakePrediction:
    item_id: str
    scores: dict[str, float]


class _FakeDaemonClient:
    def __init__(self, scores_by_id: dict[str, dict[str, float]], *, fail: bool = False) -> None:
        self.scores_by_id = scores_by_id
        self.fail = fail
        self.calls: list[tuple[str, tuple[str, ...] | None, bool]] = []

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
        return [_FakePrediction(item_id=it.id, scores=dict(self.scores_by_id[it.id])) for it in items]


class _FakeCatalogHandle:
    def __init__(self, scores_by_id: dict[str, dict[str, float]]) -> None:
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
        return [_FakePrediction(item_id=it.id, scores=dict(self.scores_by_id[it.id])) for it in items]


class _FakeCatalog:
    def __init__(self, scores_by_id: dict[str, dict[str, float]]) -> None:
        self.handle = _FakeCatalogHandle(scores_by_id)
        self.adapters: dict[str, Any] = {}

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
    assert all(r.stack == DEFAULT_STACK for r in results)
    assert results[0].accepted_labels == ("auth",)
    # recall preset model_threshold is 0.35 -> 0.36 is accepted (recall-biased default)
    assert results[1].accepted_labels == ("auth", "cli")
    assert catalog.handle.calls == 0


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


def test_toml_concepts_preset_and_per_class_override_precedence():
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

    # recall preset keeps cli (0.40 >= 0.35), while per-class auth=0.80 rejects auth (0.65 < 0.80)
    results = scorer.score(items_from_paths(["src/a.py"]))
    assert results[0].preset == "recall"
    assert results[0].accepted_labels == ("cli",)
    assert results[0].decisions == {"auth": "reject", "cli": "accept"}

    # call-site FilterConfig override takes highest precedence over rco.toml
    precision_res = scorer.score(
        items_from_paths(["src/a.py"]),
        filter_config=FilterConfig(preset="precision"),
    )
    assert precision_res[0].preset == "precision"
    assert precision_res[0].accepted_labels == ()


def test_stack_config_switch_and_validation():
    scorer_proto = ConceptScorer()
    assert scorer_proto.stack == "prototype"

    scorer_linear = ConceptScorer(stack="linear")
    assert scorer_linear.stack == "linear"

    with pytest.raises(UsageError):
        ConceptScorer(stack="unknown_head")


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
