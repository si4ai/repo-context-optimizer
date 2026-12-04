"""tools/concept_train.py: deterministic TF-IDF plus logistic regression."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import concept_train as ct  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "baseline" / "concepts"
SRC = ROOT / "src"


def test_item_tokens_are_lowercase_and_split():
    ev = {"doc": "http client helper", "defs": ["HttpClient", "base_coder"], "imports": ["urllib"]}
    toks = ct.item_tokens("file", "src/net/http_client.py", ev)
    assert toks
    assert all(t == t.lower() and t.isascii() and " " not in t for t in toks)
    assert "http" in toks and "client" in toks
    assert "base" in toks and "coder" in toks
    assert "file" in toks


def test_vocab_and_vectorize_are_deterministic():
    items = [
        {"tokens": ["cli", "parser", "cli"]},
        {"tokens": ["parser", "cli", "http"]},
        {"tokens": ["rare"]},
    ]
    v1, i1 = ct.build_vocab(items)
    v2, i2 = ct.build_vocab(items)
    assert v1 == v2 and i1 == i2
    # min_df 2 drops 'rare'
    assert "rare" not in v1
    assert "cli" in v1 and "parser" in v1
    idx = {t: i for i, t in enumerate(v1)}
    x = ct.vectorize(["cli", "cli", "parser"], idx, i1)
    y = ct.vectorize(["cli", "cli", "parser"], idx, i1)
    assert x == y
    assert abs(sum(a * a for a in x) - 1.0) < 1e-9


def test_fit_ovr_is_deterministic_and_separates():
    # two obvious directions; same bytes on a second fit
    xs = [
        [1.0, 0.0],
        [0.9, 0.1],
        [0.0, 1.0],
        [0.1, 0.9],
    ]
    ys = [1, 1, 0, 0]
    w1, b1 = ct.fit_ovr(xs, ys, l2=1.0, epochs=40, step=0.8)
    w2, b2 = ct.fit_ovr(xs, ys, l2=1.0, epochs=40, step=0.8)
    assert w1 == w2 and b1 == b2
    p_pos = ct._sigmoid(ct._dot(w1, xs[0]) + b1)
    p_neg = ct._sigmoid(ct._dot(w1, xs[2]) + b1)
    assert p_pos > p_neg


def test_drop_decisions_require_an_overall_win_and_support():
    def row(model_f1, base_f1, support):
        return {
            "model": {"f1": model_f1},
            "baseline": {"f1": base_f1},
            "support": support,
            "beats_f1": model_f1 > base_f1,
        }

    losing = {
        "overall_beats_baseline": {"heldout_structured": False},
        "per_concept": {
            "layer.cli": {"heldout_structured": row(0.1, 0.6, 10)},
        },
    }
    assert ct.drop_decisions(losing) == []

    winning = {
        "overall_beats_baseline": {"heldout_structured": True},
        "per_concept": {
            "layer.cli": {"heldout_structured": row(0.1, 0.6, 10)},
            "layer.tests": {"heldout_structured": row(0.9, 0.8, 8)},
            "net.http": {"heldout_structured": row(0.2, 0.5, 2)},  # support too low
        },
    }
    drops = ct.drop_decisions(winning)
    assert [d["id"] for d in drops] == ["layer.cli"]
    d = drops[0]
    assert d["dropped_reason"]
    assert d["evidence"].endswith("model-tfidf-lr-run.json")
    assert d["dropped_on"]
    assert d["revisit_when"]
    assert d["support"] == 10


def test_apply_drops_keeps_the_id_and_records_why():
    tax = {
        "concepts": [
            {"id": "layer.cli", "status": "trained", "group": "layer"},
            {"id": "layer.api", "status": "trained", "group": "layer"},
        ]
    }
    drops = [{
        "id": "layer.cli",
        "dropped_reason": "did not beat the names baseline",
        "evidence": "docs/baseline/concepts/model-tfidf-lr-run.json",
        "dropped_on": "2026-11-28",
        "revisit_when": "more labels",
    }]
    out = ct.apply_drops(tax, drops)
    by = {c["id"]: c for c in out["concepts"]}
    assert by["layer.cli"]["status"] == "dropped"
    assert by["layer.cli"]["dropped_reason"]
    assert by["layer.api"]["status"] == "trained"


def test_feature_file_covers_every_label_and_is_lowercase():
    feat = json.loads((DATA / "tfidf-features.json").read_text(encoding="utf-8"))
    assert feat["n_items"] == 532
    assert feat["n_items"] == len(feat["items"])
    assert feat["corpus_version"] == "1.0.0"
    for it in feat["items"]:
        assert it["tokens"]
        assert all(t == t.lower() and t.isascii() for t in it["tokens"])
        assert it["split"] in {"train", "heldout"}
        assert it["concepts"]


def test_committed_model_schema_and_run_scores():
    model = json.loads((DATA / "model-tfidf-lr.json").read_text(encoding="utf-8"))
    run = json.loads((DATA / "model-tfidf-lr-run.json").read_text(encoding="utf-8"))
    assert model["algorithm"] == "tfidf-ovr-lr"
    assert model["seed"] == 0
    assert model["taxonomy_version"] == "3.0.0"
    assert model["corpus_version"] == "1.0.0"
    assert len(model["concepts"]) == 52
    assert len(model["vocab"]) == len(model["idf"]) == 913
    for cid in model["concepts"]:
        assert len(model["weights"][cid]) == 913
        assert cid in model["bias"]
    # overall: fits the train set, does not beat names on held-out
    tr = run["splits"]["train"]
    st = run["splits"]["heldout_structured"]
    fl = run["splits"]["heldout_flat"]
    assert tr["model"]["micro"]["f1"] == 0.805
    assert st["model"]["micro"]["f1"] == 0.422
    assert fl["model"]["micro"]["f1"] == 0.341
    assert st["baseline"]["micro"]["f1"] == 0.601
    assert fl["baseline"]["micro"]["f1"] == 0.498
    assert st["beats_micro_f1"] is False
    assert fl["beats_micro_f1"] is False
    assert run["drop_decisions"] == []
    assert run["drops_applied"] is False
    assert "did not beat" in run["drops_skipped_reason"]


def test_rescoring_the_committed_model_matches_the_run_file():
    tax = json.loads((DATA / "taxonomy.json").read_text(encoding="utf-8"))
    corpus = json.loads((DATA / "corpus.json").read_text(encoding="utf-8"))
    features = json.loads((DATA / "tfidf-features.json").read_text(encoding="utf-8"))
    model = json.loads((DATA / "model-tfidf-lr.json").read_text(encoding="utf-8"))
    baseline = json.loads((DATA / "baseline-run.json").read_text(encoding="utf-8"))
    run = json.loads((DATA / "model-tfidf-lr-run.json").read_text(encoding="utf-8"))
    fresh = ct.compare_to_baseline(model, features, corpus, baseline)
    for name in ct.SPLIT_SETS:
        assert fresh["splits"][name]["model"]["micro"] == run["splits"][name]["model"]["micro"]
        assert fresh["splits"][name]["model"]["macro"] == run["splits"][name]["model"]["macro"]
    assert fresh["per_concept"] == run["per_concept"]


def test_retrain_matches_the_committed_model():
    # about five seconds; locks the "same seed, same data, same bytes" rule
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "concept_train.py"), "check", "--dir", str(DATA)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["ok"] is True
    assert out["errors"] == []


def test_trainer_is_not_part_of_the_runtime_package():
    py = list(SRC.rglob("*.py"))
    assert py, "expected the rco package under src/"
    hits = []
    for path in py:
        text = path.read_text(encoding="utf-8")
        if "concept_train" in text or "model-tfidf-lr" in text:
            hits.append(str(path.relative_to(ROOT)))
    assert hits == []
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "sklearn" not in pyproject and "scikit-learn" not in pyproject


def test_usage_line_names_features_not_out():
    assert "[--features FEATURES]" in (ct.__doc__ or "")
    assert "[--out FEATURES]" not in (ct.__doc__ or "")


def test_check_fails_when_a_per_concept_run_row_is_edited(tmp_path):
    # mutant M5: layer.io structured F1 edited to 0.9 with beats_f1 true
    dest = tmp_path / "model-tfidf-lr-run.json"
    run = json.loads((DATA / "model-tfidf-lr-run.json").read_text(encoding="utf-8"))
    row = run["per_concept"]["layer.io"]["heldout_structured"]
    row["model"] = dict(row["model"], f1=0.9)
    row["beats_f1"] = True
    dest.write_text(ct._dump(run), encoding="ascii")
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "concept_train.py"),
            "check",
            "--dir",
            str(DATA),
            "--run",
            str(dest),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["ok"] is False
    assert any("run" in e for e in out["errors"])

def test_train_apply_drops_on_a_tmp_copy_does_not_crash(tmp_path):
    # the committed model does not beat names overall, so no concept is
    # dropped; this still has to exit 0 and leave taxonomy.json unchanged
    dest = tmp_path / "concepts"
    shutil.copytree(DATA, dest)
    tax_before = (dest / "taxonomy.json").read_bytes()
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "concept_train.py"),
            "train",
            "--apply-drops",
            "--dir",
            str(dest),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["drops_applied"] is False
    assert out["n_drop_decisions"] == 0
    assert (dest / "taxonomy.json").read_bytes() == tax_before
    run = json.loads((dest / "model-tfidf-lr-run.json").read_text(encoding="utf-8"))
    assert run["drop_decisions"] == []
    assert run["drops_applied"] is False
