"""integration tests: rco.concepts in-process scoring against real hybrid-classifier 0.2.0 artifacts."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

hc = pytest.importorskip("hybrid_classifier")

from hybrid_classifier.models import Item  # noqa: E402
from hybrid_classifier.runtime.catalog import ClassifierCatalog  # noqa: E402
from hybrid_classifier.config.loader import load_config  # noqa: E402

from rco.concepts.items import items_from_paths  # noqa: E402
from rco.concepts.scorer import ConceptScorer, packaged_config_path  # noqa: E402
from rco.concepts.signals import RcoSignalAdapter  # noqa: E402
from rco.core.filters import FilterConfig  # noqa: E402

PROFILES = ("recall", "balanced", "precision")

FILES = {
    "src/app/cli.py": b"import argparse\n\ndef main():\n    parser = argparse.ArgumentParser()\n    parser.add_argument('--verbose')\n",
    "src/app/server.py": b"from http.server import HTTPServer\n\nclass handler:\n    def do_GET(self):\n        pass\n",
    "src/app/store.py": b"import sqlite3\n\nclass store:\n    def save(self, row):\n        sqlite3.connect('db').execute('insert into t values (?)', row)\n",
    "tests/test_cli.py": b"def test_main():\n    assert True\n",
}
LABELS = {
    "src/app/cli.py": ["layer.cli"],
    "src/app/server.py": ["layer.api", "net.http", "net.server"],
    "src/app/store.py": ["layer.persistence"],
    "tests/test_cli.py": ["layer.tests"],
}


def _rows(adapter: RcoSignalAdapter, paths: list[str], group: str) -> list[dict]:
    rows = []
    for it in items_from_paths(paths):
        rows.append({
            "id": f"{group}:{it.id}",
            "text": adapter.to_text(it),
            "labels": LABELS[it.id],
            "group": group,
            "metadata": {"kind": "file", "paths": [it.id], "repo": group},
        })
    return rows


@pytest.fixture()
def trained(tmp_path: Path) -> Path:
    """train a tiny rco_concepts artifact with the packaged config in a scratch cwd."""
    cfg = tmp_path / "hybrid-classifier.toml"
    shutil.copy(packaged_config_path(), cfg)
    adapter = RcoSignalAdapter(FILES)
    rows = _rows(adapter, sorted(FILES), "trainrepo")
    data = tmp_path / "train.jsonl"
    data.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="ascii")
    proc = subprocess.run(
        [sys.executable, "-m", "hybrid_classifier.cli.main", "train", "--config", str(cfg),
         "--classifier", "rco_concepts", "--input", str(data)],
        cwd=tmp_path, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        pytest.fail(f"hc train failed: {proc.stderr[-800:]}")
    return tmp_path


def _hc_predict(work: Path, items, profile: str, adapter) -> dict[str, tuple[str, ...]]:
    cat = ClassifierCatalog(load_config(work / "hybrid-classifier.toml"))
    if adapter is not None:
        cat.set_feature_adapter("rco_concepts", adapter)
    preds = cat.predict("rco_concepts", list(items), profiles=(profile,), allow_judge=False)
    return {p.item_id: tuple(sorted(p.for_profile(profile).accepted_labels)) for p in preds}


def test_in_process_matches_hc_predict_for_every_profile(trained: Path, monkeypatch):
    monkeypatch.chdir(trained)
    adapter = RcoSignalAdapter(FILES)
    items = items_from_paths(sorted(FILES))
    scorer = ConceptScorer(config_path=trained / "hybrid-classifier.toml", signal_adapter=adapter)
    for profile in PROFILES:
        got = scorer.score(items, filter_config=FilterConfig(preset=profile))
        want = _hc_predict(trained, items, profile, adapter)
        assert all(r.backend == "in_process" for r in got)
        assert {r.item_id: r.accepted_labels for r in got} == want, profile
        assert all(r.stack == "linear" for r in got)
        assert all(r.artifact_version.startswith("v") for r in got)


def test_prerendered_rows_match_live_items(trained: Path, monkeypatch):
    monkeypatch.chdir(trained)
    adapter = RcoSignalAdapter(FILES)
    items = items_from_paths(sorted(FILES))
    prerendered = [Item(id=it.id, text=adapter.to_text(it), metadata=dict(it.metadata)) for it in items]
    scorer = ConceptScorer(config_path=trained / "hybrid-classifier.toml", signal_adapter=adapter)
    live = scorer.score(items)
    rows = scorer.score(prerendered)
    assert [r.scores for r in live] == [r.scores for r in rows]
    assert [r.accepted_labels for r in live] == [r.accepted_labels for r in rows]


def test_profile_ordering_recall_superset(trained: Path, monkeypatch):
    monkeypatch.chdir(trained)
    adapter = RcoSignalAdapter(FILES)
    items = items_from_paths(sorted(FILES))
    scorer = ConceptScorer(config_path=trained / "hybrid-classifier.toml", signal_adapter=adapter)
    sets = {
        p: {r.item_id: set(r.accepted_labels) for r in scorer.score(items, filter_config=FilterConfig(preset=p))}
        for p in PROFILES
    }
    for it in items:
        assert sets["precision"][it.id] <= sets["balanced"][it.id] <= sets["recall"][it.id]


def test_missing_artifact_returns_unavailable_with_train_hint(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "hybrid-classifier.toml"
    shutil.copy(packaged_config_path(), cfg)
    scorer = ConceptScorer(config_path=cfg, signal_adapter=RcoSignalAdapter(FILES))
    results = scorer.score(items_from_paths(sorted(FILES)))
    assert results and all(r.backend == "unavailable" for r in results)
    assert all("hc train --config CONFIG --classifier rco_concepts" in r.note for r in results)


def test_missing_config_file_returns_unavailable(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    scorer = ConceptScorer(config_path=tmp_path / "absent.toml")
    results = scorer.score(items_from_paths(["src/app/cli.py"]))
    assert results[0].backend == "unavailable"
    assert "absent.toml" in results[0].note


def test_packaged_config_validates_with_hc(tmp_path: Path):
    cfg = load_config(packaged_config_path())
    spec = cfg.classifiers["rco_concepts"]
    assert spec.default_profile == "recall"
    assert set(spec.profiles) == set(PROFILES)
