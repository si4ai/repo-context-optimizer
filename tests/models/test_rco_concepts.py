"""rco concepts shadow candidate: external model directory, opt-in shadow logging."""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
from pathlib import Path

import pytest

from rco.concepts.scorer import ConceptScorer
from rco.core.filters import FilterConfig
from rco.models import rco_concepts as M
from rco.models.rco_concepts import shadow

MODEL = os.environ.get("RCO_TEST_CONCEPTS_MODEL", "")
needs_model = pytest.mark.skipif(not MODEL or not Path(MODEL).is_dir(),
                                 reason="external rco_concepts shadow model not configured")


class Item:
    def __init__(self, id, text=""):
        self.id = id
        self.text = text
        self.paths = (id,)
        self.metadata = {}


RENDERED = "id=a.py\npaths=a.py\nlangs=python\nsymbols=train_model\nexternals=torch"


def _tiny_model(tmp_path: Path, **over) -> Path:
    d = tmp_path / "model"
    d.mkdir()
    labels = ["cs.ml", "layer.cli", "net.http"]
    dims = 8
    head = {"type": "linear_logistic", "dims": dims, "labels": labels,
            "weights": {l: [0.0] * dims for l in labels},
            "biases": {"cs.ml": -9.0, "layer.cli": 0.0, "net.http": 9.0}}
    head.update(over.get("head", {}))
    (d / "head.json").write_text(json.dumps(head), encoding="utf-8")
    (d / "calibrator.json").write_text(json.dumps(over.get("cal", {"method": "temperature", "temperature": 0.7})))
    profiles = over.get("profiles", {
        "recall": {"default_band": {"low": 0.55, "high": 0.75}, "gray_fallback": "accept"},
        "balanced": {"default_band": {"low": 0.45, "high": 0.55}, "gray_fallback": "undecided"},
    })
    (d / "profiles.json").write_text(json.dumps(profiles))
    files = {n: hashlib.sha256((d / n).read_bytes()).hexdigest()
             for n in ("head.json", "calibrator.json", "profiles.json")}
    (d / "manifest.json").write_text(json.dumps({"files": files, "champion": "tiny"}))
    return d


def _rows(log: Path) -> list[dict]:
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------- decisions


def test_band_decision_boundaries_and_gray_fallbacks():
    assert M.band_decision(0.76, 0.55, 0.75, "accept") == ("accept", True)
    assert M.band_decision(0.75, 0.55, 0.75, "accept") == ("gray", True)
    assert M.band_decision(0.55, 0.55, 0.75, "accept") == ("gray", True)
    assert M.band_decision(0.5499, 0.55, 0.75, "accept") == ("reject", False)
    assert M.band_decision(0.5, 0.45, 0.55, "undecided") == ("gray", False)
    assert M.band_decision(0.5, 0.45, 0.55, "reject") == ("gray", False)
    assert M.band_decision(0.44, 0.45, 0.55, "accept") == ("reject", False)


def test_temperature_scale_direction_and_identity():
    assert M.temperature_scale(0.3, 1.0) == pytest.approx(0.3)
    # T < 1 sharpens: a score below 0.5 moves down, above 0.5 moves up
    assert M.temperature_scale(0.3, 0.7) < 0.3
    assert M.temperature_scale(0.8, 0.7) > 0.8
    assert M.temperature_scale(0.0, 0.7) >= 0.0
    assert M.temperature_scale(1.0, 0.7) <= 1.0


def test_hash_project_is_deterministic_and_normalized():
    a = M.hash_project("train model torch", 32)
    assert a == M.hash_project("TRAIN MODEL TORCH", 32)
    assert math.sqrt(sum(v * v for v in a)) == pytest.approx(1.0)
    assert M.hash_project("", 32) == [0.0] * 32


def test_tiny_model_scores_recall_band_and_overlay(tmp_path):
    model = M.load_model(_tiny_model(tmp_path))
    plain = M.score_text(model, "id=x\nsymbols=parse")
    assert plain.accepted == ("net.http",)  # bias 0 -> 0.5, below the recall low 0.55
    assert "layer.cli" not in plain.gray
    gray = M.score_text(model, "id=x\nsymbols=parse", profile="balanced")
    assert "layer.cli" in gray.gray and "layer.cli" not in gray.accepted
    assert plain.overlay_added is False
    ml = M.score_text(model, "id=x\nexternals=torch")
    assert "cs.ml" in ml.accepted and ml.overlay_added is True
    with pytest.raises(M.ModelError):
        M.score_text(model, "x", profile="nope")


def test_overlay_tokens_keep_underscores_and_ignore_case(tmp_path):
    model = M.load_model(_tiny_model(tmp_path))
    assert M.overlay_fires(model, "symbols=TORCH")
    assert not M.overlay_fires(model, "symbols=modelling")  # whole tokens only
    assert not M.overlay_fires(model, "symbols=train_model")  # underscore token is not split
    assert M.overlay_fires(model, "symbols=train")


def test_packaged_overlay_matches_taxonomy_cs_ml():
    ov = M.packaged_overlay()
    tax = json.loads((Path(__file__).resolve().parents[2] / "docs/baseline/concepts/taxonomy.json").read_text())
    cs = next(c for c in tax["concepts"] if c["id"] == "cs.ml")
    assert ov["label"] == "cs.ml"
    assert sorted(ov["vocab"]) == sorted(set(cs["names"]) | set(cs["imports"]))
    assert ov["shadow_only"] is True and ov["promoted"] is False


# ---------------------------------------------------------------- fail open loading


def test_missing_model_directory_fails_open(tmp_path):
    with pytest.raises(M.ModelError):
        M.load_model(None)
    with pytest.raises(M.ModelError):
        M.load_model("")
    with pytest.raises(M.ModelError):
        M.load_model(tmp_path / "absent")


@pytest.mark.parametrize("broken", ["missing_head", "corrupt_head", "tampered_head", "bad_calibrator",
                                    "no_recall", "bad_manifest", "escaping_name", "wrong_dims"])
def test_corrupt_model_raises_model_error(tmp_path, broken):
    d = _tiny_model(tmp_path)
    if broken == "missing_head":
        (d / "head.json").unlink()
    elif broken == "corrupt_head":
        (d / "head.json").write_text("{not json")
        _rehash(d)
    elif broken == "tampered_head":
        (d / "head.json").write_text((d / "head.json").read_text() + " ")
    elif broken == "bad_calibrator":
        (d / "calibrator.json").write_text(json.dumps({"method": "platt"}))
        _rehash(d)
    elif broken == "no_recall":
        (d / "profiles.json").write_text(json.dumps({"balanced": {"default_band": {"low": 0.4, "high": 0.5}}}))
        _rehash(d)
    elif broken == "bad_manifest":
        (d / "manifest.json").write_text("[]")
    elif broken == "escaping_name":
        man = json.loads((d / "manifest.json").read_text())
        man["files"]["../head.json"] = "0" * 64
        (d / "manifest.json").write_text(json.dumps(man))
    elif broken == "wrong_dims":
        h = json.loads((d / "head.json").read_text())
        h["weights"]["cs.ml"] = [0.0] * 3
        (d / "head.json").write_text(json.dumps(h))
        _rehash(d)
    with pytest.raises(M.ModelError):
        M.load_model(d)


def _rehash(d: Path) -> None:
    man = json.loads((d / "manifest.json").read_text())
    man["files"] = {n: hashlib.sha256((d / n).read_bytes()).hexdigest() for n in man["files"]}
    (d / "manifest.json").write_text(json.dumps(man))


# ---------------------------------------------------------------- scorer hook


def _score(scorer, items):
    return scorer.score(items)


def test_default_scorer_writes_no_shadow_log(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    items = [Item("a.py", RENDERED)]
    base = ConceptScorer().score(items)
    assert ConceptScorer(shadow_mode="off", shadow_model=str(tmp_path)).score(items) == base
    assert not (tmp_path / ".rco").exists()


def test_shadow_mode_keeps_live_results_and_logs_one_row_per_item(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _tiny_model(tmp_path)
    items = [Item("a.py", RENDERED), Item("b.py", "id=b.py\npaths=b.py\nsymbols=parse")]
    base = ConceptScorer().score(items)
    log = tmp_path / "logs" / "c.jsonl"
    got = ConceptScorer(shadow_mode="shadow", shadow_model=d, shadow_log=log).score(items)
    assert got == base
    rows = _rows(log)
    assert len(rows) == 2
    for row in rows:
        assert set(shadow.FIELDS) <= set(row)
        assert row["classifier_pred"] != "unscored"
        assert row["latency_ms"] >= 0
    assert rows[0]["overlay_added"] is True and "cs.ml" in rows[0]["classifier_pred"]
    assert rows[0]["status_quo_decision"] == sorted(base[0].accepted_labels)
    ConceptScorer(shadow_mode="shadow", shadow_model=d, shadow_log=log).score(items)
    assert len(_rows(log)) == 4


def test_env_knobs_enable_shadow(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _tiny_model(tmp_path)
    monkeypatch.setenv(shadow.ENV_MODE, "shadow")
    monkeypatch.setenv(shadow.ENV_MODEL, str(d))
    monkeypatch.setenv(shadow.ENV_LOG, "env.jsonl")
    ConceptScorer().score([Item("a.py", RENDERED)])
    assert len(_rows(tmp_path / "env.jsonl")) == 1
    monkeypatch.delenv(shadow.ENV_LOG)
    ConceptScorer().score([Item("a.py", RENDERED)])
    assert (tmp_path / shadow.DEFAULT_LOG).is_file()


def test_item_without_rendered_text_and_no_adapter_is_unscored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _tiny_model(tmp_path)
    log = tmp_path / "c.jsonl"
    ConceptScorer(shadow_mode="shadow", shadow_model=d, shadow_log=log).score([Item("a.py")])
    row = _rows(log)[0]
    assert row["classifier_pred"] == "unscored" and row["confidence"] is None and row["agree"] is None


def test_adapter_text_is_used_when_item_carries_none(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _tiny_model(tmp_path)
    calls = []

    class Adapter:
        def to_text(self, item):
            calls.append(item.id)
            return RENDERED

    log = tmp_path / "c.jsonl"
    ConceptScorer(signal_adapter=Adapter(), shadow_mode="shadow", shadow_model=d, shadow_log=log).score(
        [Item("a.py")])
    assert _rows(log)[0]["classifier_pred"] != "unscored"
    assert calls.count("a.py") >= 1


@pytest.mark.parametrize("failure", ["no_model", "absent_model", "corrupt_model", "bad_mode", "unwritable_log"])
def test_shadow_failure_is_fail_open(tmp_path, monkeypatch, capsys, failure):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(shadow.ENV_MODEL, raising=False)
    d = _tiny_model(tmp_path)
    items = [Item("a.py", RENDERED)]
    base = ConceptScorer().score(items)
    kw = {"shadow_mode": "shadow", "shadow_model": d, "shadow_log": tmp_path / "c.jsonl"}
    if failure == "no_model":
        kw["shadow_model"] = None
    elif failure == "absent_model":
        kw["shadow_model"] = tmp_path / "absent"
    elif failure == "corrupt_model":
        (d / "head.json").write_text("{")
    elif failure == "bad_mode":
        kw["shadow_mode"] = "active"
    elif failure == "unwritable_log":
        blocker = tmp_path / "file"
        blocker.write_text("x")
        kw["shadow_log"] = blocker / "c.jsonl"
    got = ConceptScorer(**kw).score(items)
    assert got == base
    err = capsys.readouterr().err
    assert "shadow classifier skipped" in err and "live concept result is unchanged" in err
    assert not (tmp_path / "c.jsonl").exists()


def test_shadow_needs_no_hybrid_classifier(tmp_path, monkeypatch):
    import sys
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "hybrid_classifier", None)
    d = _tiny_model(tmp_path)
    log = tmp_path / "c.jsonl"
    ConceptScorer(shadow_mode="shadow", shadow_model=d, shadow_log=log).score([Item("a.py", RENDERED)])
    assert len(_rows(log)) == 1
    src = "".join(p.read_text(encoding="utf-8") for p in (Path(M.__file__).parent).glob("*.py"))
    assert "hybrid_classifier" not in src


def test_shadow_does_not_read_repo_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _tiny_model(tmp_path)
    from rco.core import gitread
    reads: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        reads.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    ConceptScorer(shadow_mode="shadow", shadow_model=d, shadow_log=tmp_path / "c.jsonl").score(
        [Item("a.py", RENDERED), Item("b.py")])
    assert reads == []


# ---------------------------------------------------------------- real candidate parity


@needs_model
def test_external_candidate_matches_hc_heldout_scores_and_overlay():
    model = M.load_model(MODEL)
    root = Path(MODEL).parent
    texts = json.loads((root / "test_texts.json").read_text())
    ref_path = Path(MODEL) / "scratch_diag.json"
    diag = json.loads(ref_path.read_text()) if ref_path.exists() else None
    assert model.champion == "ucb-t000-5389f1"
    assert model.bands["recall"] == (0.55, 0.75, "accept")
    if diag is None:
        pytest.skip("reference scores not present")
    tp = fp = fn = 0
    for row, ref, gold in zip(texts, diag["test_cal"], diag["test_gold"]):
        s = M.score_text(model, row["text"])
        for label in model.labels:
            assert abs(s.scores[label] - ref[label]) < 1e-12
        pred = set(s.accepted)
        g = set(gold)
        tp += len(pred & g)
        fp += len(pred - g)
        fn += len(g - pred)
    p = tp / (tp + fp)
    r = tp / (tp + fn)
    assert (round(2 * p * r / (p + r), 4), round(p, 4), round(r, 4), tp, fp, fn) == (0.4234, 0.5691, 0.3371, 177, 134, 348)
