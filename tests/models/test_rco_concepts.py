"""rco concepts shadow model: bundled bge-base v0001, opt-in shadow logging."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pytest

from rco import cli
from rco.concepts.scorer import ConceptScorer
from rco.core import fixture
from rco.models import rco_concepts as M
from rco.models.rco_concepts import shadow

BUNDLED = Path(M.__file__).parent / "v0001"
LABELS = ["cs.ml", "layer.cli", "net.http"]
DIMS = 8


class Item:
    def __init__(self, id, text=""):
        self.id = id
        self.text = text
        self.paths = (id,)
        self.metadata = {}


RENDERED = "id=a.py\npaths=a.py\nlangs=python\nsymbols=train_model\nexternals=torch"


def _tiny_model(tmp_path: Path, **over) -> Path:
    d = tmp_path / "model"
    d.mkdir(exist_ok=True)
    # zero weights: the score of a label is the sigmoid of its bias
    head = {"type": "linear_logistic", "dims": DIMS, "labels": LABELS,
            "weights": {l: [0.0] * DIMS for l in LABELS},
            "biases": {"cs.ml": -9.0, "layer.cli": 0.0, "net.http": 9.0}}
    head.update(over.get("head", {}))
    (d / "head.json").write_text(json.dumps(head), encoding="utf-8")
    profiles = over.get("profiles", {
        "recall": {"default_band": {"low": 0.35, "high": 0.55}, "gray_fallback": "accept"},
        "balanced": {"default_band": {"low": 0.40, "high": 0.55}, "gray_fallback": "undecided"},
    })
    (d / "profiles.json").write_text(json.dumps(profiles))
    files = {n: hashlib.sha256((d / n).read_bytes()).hexdigest() for n in ("head.json", "profiles.json")}
    (d / "manifest.json").write_text(json.dumps({"files": files, "version": "v0001",
                                                 "recipe": {"encoder": "BAAI/bge-base-en-v1.5"}}))
    return d


def _rehash(d: Path) -> None:
    man = json.loads((d / "manifest.json").read_text())
    man["files"] = {n: hashlib.sha256((d / n).read_bytes()).hexdigest() for n in man["files"]}
    (d / "manifest.json").write_text(json.dumps(man))


def fake_embedder(texts):
    return [[1.0] + [0.0] * (DIMS - 1) for _ in texts]


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    """the tiny override model plus a fake encoder, so no sentence-transformers is needed."""
    d = _tiny_model(tmp_path)
    monkeypatch.setenv(M.ENV_MODEL, str(d))
    monkeypatch.setattr(M, "sentence_transformer_embedder", lambda name=M.ENCODER_NAME: fake_embedder)
    return d


def _rows(log: Path) -> list[dict]:
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------- bundled model


def test_bundled_model_is_the_bge_base_v0001_candidate():
    model = M.load_model()
    assert model.version == "v0001"
    assert model.dims == 768 and len(model.labels) == 56
    assert model.encoder == "BAAI/bge-base-en-v1.5"
    assert model.bands["recall"] == (0.35, 0.55, "accept")
    man = json.loads((BUNDLED / "manifest.json").read_text())
    for name, want in man["files"].items():
        assert hashlib.sha256((BUNDLED / name).read_bytes()).hexdigest() == want
    assert not (Path(M.__file__).parent / "overlay_spec.json").exists()


def test_bundled_head_scores_match_a_direct_dot_product():
    model = M.load_model()
    vec = [math.sin(i) for i in range(768)]
    norm = math.sqrt(sum(v * v for v in vec))
    vec = [v / norm for v in vec]
    got = M.score_vectors(model, [vec])[0]
    for label in model.labels:
        z = model.biases[label] + sum(w * x for w, x in zip(model.weights[label], vec))
        assert got.scores[label] == pytest.approx(1.0 / (1.0 + math.exp(-z)), abs=1e-12)
    assert set(got.accepted) == {l for l in model.labels if got.scores[l] >= 0.35}


# ---------------------------------------------------------------- decisions


def test_band_decision_boundaries_and_gray_fallbacks():
    assert M.band_decision(0.76, 0.55, 0.75, "accept") == ("accept", True)
    assert M.band_decision(0.75, 0.55, 0.75, "accept") == ("gray", True)
    assert M.band_decision(0.55, 0.55, 0.75, "accept") == ("gray", True)
    assert M.band_decision(0.5499, 0.55, 0.75, "accept") == ("reject", False)
    assert M.band_decision(0.5, 0.45, 0.55, "undecided") == ("gray", False)
    assert M.band_decision(0.5, 0.45, 0.55, "reject") == ("gray", False)
    assert M.band_decision(0.44, 0.45, 0.55, "accept") == ("reject", False)


def test_tiny_model_scores_recall_band(tiny):
    model = M.load_model(tiny)
    plain = M.score_text(model, "id=x\nsymbols=parse", fake_embedder)
    assert plain.accepted == ("layer.cli", "net.http")  # bias 0 -> 0.5, gray in 0.35..0.55, accepted
    assert plain.gray == ("layer.cli",)
    assert "cs.ml" not in plain.accepted
    balanced = M.score_text(model, "id=x\nsymbols=parse", fake_embedder, profile="balanced")
    assert "layer.cli" in balanced.gray and "layer.cli" not in balanced.accepted
    with pytest.raises(M.ModelError):
        M.score_text(model, "x", fake_embedder, profile="nope")
    with pytest.raises(M.ModelError):
        M.head_scores(model, [0.0] * 3)


# ---------------------------------------------------------------- loading errors


def test_no_override_loads_the_bundled_model(monkeypatch, tmp_path):
    monkeypatch.delenv(M.ENV_MODEL, raising=False)
    assert M.load_model(None).dims == 768
    assert M.load_model("").dims == 768
    with pytest.raises(M.ModelError):
        M.load_model(tmp_path / "absent")


@pytest.mark.parametrize("broken", ["missing_head", "corrupt_head", "tampered_head", "bad_type",
                                    "no_recall", "bad_manifest", "missing_listed", "wrong_dims"])
def test_corrupt_model_raises_model_error(tmp_path, broken):
    d = _tiny_model(tmp_path)
    if broken == "missing_head":
        (d / "head.json").unlink()
    elif broken == "corrupt_head":
        (d / "head.json").write_text("{not json")
        _rehash(d)
    elif broken == "tampered_head":
        (d / "head.json").write_text((d / "head.json").read_text() + " ")
    elif broken == "bad_type":
        h = json.loads((d / "head.json").read_text())
        h["type"] = "mlp"
        (d / "head.json").write_text(json.dumps(h))
        _rehash(d)
    elif broken == "no_recall":
        (d / "profiles.json").write_text(json.dumps({"balanced": {"default_band": {"low": 0.4, "high": 0.5}}}))
        _rehash(d)
    elif broken == "bad_manifest":
        (d / "manifest.json").write_text("[]")
    elif broken == "missing_listed":
        man = json.loads((d / "manifest.json").read_text())
        man["files"]["extra.json"] = "0" * 64
        (d / "manifest.json").write_text(json.dumps(man))
    elif broken == "wrong_dims":
        h = json.loads((d / "head.json").read_text())
        h["weights"]["cs.ml"] = [0.0] * 3
        (d / "head.json").write_text(json.dumps(h))
        _rehash(d)
    with pytest.raises(M.ModelError):
        M.load_model(d)


def test_encoder_absent_raises_encoder_unavailable(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    with pytest.raises(M.EncoderUnavailable):
        M.sentence_transformer_embedder()


# ---------------------------------------------------------------- scorer hook


def test_default_scorer_is_fail_open_and_opt_out_writes_no_shadow_log(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    items = [Item("a.py", RENDERED)]
    base = ConceptScorer(shadow_mode="off").score(items)
    assert ConceptScorer(shadow_mode="off", shadow_model=str(tmp_path)).score(items) == base
    assert not (tmp_path / ".rco").exists()


def test_shadow_mode_keeps_live_results_and_logs_one_row_per_item(tmp_path, monkeypatch, tiny):
    monkeypatch.chdir(tmp_path)
    items = [Item("a.py", RENDERED), Item("b.py", "id=b.py\npaths=b.py\nsymbols=parse")]
    base = ConceptScorer().score(items)
    log = tmp_path / "logs" / "c.jsonl"
    got = ConceptScorer(shadow_mode="shadow", shadow_model=tiny, shadow_log=log).score(items)
    assert got == base
    rows = _rows(log)
    assert len(rows) == 2
    for row in rows:
        assert set(shadow.FIELDS) <= set(row)
        assert row["classifier_pred"] == ["layer.cli", "net.http"]
        assert row["gray_labels"] == ["layer.cli"]
        assert row["overlay_added"] is False
        assert row["model"] == "rco_concepts/v0001"
        assert row["latency_ms"] >= 0
    assert rows[0]["status_quo_decision"] == sorted(base[0].accepted_labels)
    ConceptScorer(shadow_mode="shadow", shadow_model=tiny, shadow_log=log).score(items)
    assert len(_rows(log)) == 4


def test_env_knobs_enable_shadow(tmp_path, monkeypatch, tiny):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".rco").mkdir()
    monkeypatch.setenv(shadow.ENV_MODE, "shadow")
    monkeypatch.setenv(shadow.ENV_LOG, "env.jsonl")
    ConceptScorer().score([Item("a.py", RENDERED)])
    assert len(_rows(tmp_path / "env.jsonl")) == 1
    monkeypatch.delenv(shadow.ENV_LOG)
    ConceptScorer().score([Item("a.py", RENDERED)])
    assert (tmp_path / shadow.DEFAULT_LOG).is_file()


def test_item_without_rendered_text_and_no_adapter_is_unscored(tmp_path, monkeypatch, tiny):
    monkeypatch.chdir(tmp_path)
    log = tmp_path / "c.jsonl"
    ConceptScorer(shadow_mode="shadow", shadow_model=tiny, shadow_log=log).score([Item("a.py")])
    row = _rows(log)[0]
    assert row["classifier_pred"] == "unscored" and row["confidence"] is None and row["agree"] is None


def test_adapter_text_is_used_when_item_carries_none(tmp_path, monkeypatch, tiny):
    monkeypatch.chdir(tmp_path)
    calls = []

    class Adapter:
        def to_text(self, item):
            calls.append(item.id)
            return RENDERED

    log = tmp_path / "c.jsonl"
    ConceptScorer(signal_adapter=Adapter(), shadow_mode="shadow", shadow_model=tiny, shadow_log=log).score(
        [Item("a.py")])
    assert _rows(log)[0]["classifier_pred"] != "unscored"
    assert calls.count("a.py") >= 1


@pytest.mark.parametrize("failure", ["absent_model", "corrupt_model", "bad_mode", "unwritable_log", "no_encoder"])
def test_shadow_failure_is_fail_open(tmp_path, monkeypatch, capsys, tiny, failure):
    from rco.models.rco_concepts import shadow
    monkeypatch.setattr(shadow, "_skip_noted", False)
    monkeypatch.chdir(tmp_path)
    items = [Item("a.py", RENDERED)]
    base = ConceptScorer().score(items)
    kw = {"shadow_mode": "shadow", "shadow_model": tiny, "shadow_log": tmp_path / "c.jsonl"}
    if failure == "absent_model":
        kw["shadow_model"] = tmp_path / "absent"
    elif failure == "corrupt_model":
        (tiny / "head.json").write_text("{")
    elif failure == "bad_mode":
        kw["shadow_mode"] = "active"
    elif failure == "unwritable_log":
        blocker = tmp_path / "file"
        blocker.write_text("x")
        kw["shadow_log"] = blocker / "c.jsonl"
    elif failure == "no_encoder":
        def missing(name=M.ENCODER_NAME):
            raise M.EncoderUnavailable("sentence-transformers is not installed")
        monkeypatch.setattr(M, "sentence_transformer_embedder", missing)
    got = ConceptScorer(**kw).score(items)
    assert got == base
    err = capsys.readouterr().err
    assert "shadow classifier skipped" in err and "live concept result is unchanged" in err
    assert not (tmp_path / "c.jsonl").exists()


def test_shadow_needs_no_hybrid_classifier(tmp_path, monkeypatch, tiny):
    import sys
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "hybrid_classifier", None)
    log = tmp_path / "c.jsonl"
    ConceptScorer(shadow_mode="shadow", shadow_model=tiny, shadow_log=log).score([Item("a.py", RENDERED)])
    assert len(_rows(log)) == 1
    src = "".join(p.read_text(encoding="utf-8") for p in (Path(M.__file__).parent).glob("*.py"))
    assert "hybrid_classifier" not in src


def test_shadow_does_not_read_repo_files(tmp_path, monkeypatch, tiny):
    monkeypatch.chdir(tmp_path)
    from rco.core import gitread
    reads: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        reads.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    ConceptScorer(shadow_mode="shadow", shadow_model=tiny, shadow_log=tmp_path / "c.jsonl").score(
        [Item("a.py", RENDERED), Item("b.py")])
    assert reads == []


# ---------------------------------------------------------------- rco map --for hook

FILES = {
    "pkg/__init__.py": "",
    "pkg/core.py": "import json\n\n\ndef add(a, b):\n    return a + b\n",
    "pkg/use.py": "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n",
    "pkg/http_api.py": "from pkg.core import add\n\n\ndef route(req):\n    return add(req, 1)\n",
    "tests/test_core.py": "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
}


@pytest.fixture
def repo(tmp_path):
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    return root


def _map(repo: Path, *extra: str, capsys) -> tuple[int, str, str]:
    code = cli.main(["map", "--for", "pkg/use.py", "--repo", str(repo), *extra])
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_map_shadow_logs_query_and_files_without_changing_output(repo, tmp_path, monkeypatch, capsys, tiny):
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    base = _map(repo, capsys=capsys)
    log = tmp_path / "m.jsonl"
    got = _map(repo, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert got[0] == base[0] and got[1] == base[1]
    rows = _rows(log)
    assert rows[0]["kind"] == "query" and rows[0]["query"] == "pkg/use.py"
    files = [r for r in rows if r["kind"] == "file"]
    assert files and {r["path"] for r in files} >= {"pkg/use.py", "pkg/core.py"}
    for r in rows:
        assert set(shadow.FIELDS) <= set(r)
        assert r["model"] == "rco_concepts/v0001"
    assert any(r["status_quo_decision"] == "selected" for r in files)
    js_base = _map(repo, "--format", "json", capsys=capsys)
    js = _map(repo, "--format", "json", "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert js[0] == js_base[0] and js[1] == js_base[1]
    assert len(_rows(log)) == 2 * len(rows)


def test_map_shadow_task_text_scores_every_code_file(repo, tmp_path, monkeypatch, capsys, tiny):
    log = tmp_path / "t.jsonl"
    code = cli.main(["map", "--for", "add two numbers", "--repo", str(repo),
                     "--classifier-mode", "shadow", "--shadow-log", str(log)])
    capsys.readouterr()
    assert code in (0, 1)
    rows = _rows(log)
    assert rows[0]["kind"] == "query" and rows[0]["query"] == "add two numbers"
    assert {r["path"] for r in rows if r["kind"] == "file"} >= set(FILES)


def test_map_shadow_default_on_and_opt_out(repo, tmp_path, monkeypatch, capsys, tiny):
    monkeypatch.chdir(tmp_path)
    (repo / ".rco").mkdir()
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    _map(repo, capsys=capsys)
    rows = _rows(repo / shadow.DEFAULT_LOG)
    assert rows[0]["kind"] == "query"
    _map(repo, "--classifier-mode", "off", capsys=capsys)
    assert len(_rows(repo / shadow.DEFAULT_LOG)) == len(rows)
    monkeypatch.setenv(shadow.ENV_MODE, "off")
    _map(repo, capsys=capsys)
    assert len(_rows(repo / shadow.DEFAULT_LOG)) == len(rows)


def test_map_without_for_does_not_shadow(repo, tmp_path, monkeypatch, capsys, tiny):
    log = tmp_path / "n.jsonl"
    assert cli.main(["map", "--repo", str(repo), "--classifier-mode", "shadow", "--shadow-log", str(log)]) == 0
    capsys.readouterr()
    assert not log.exists()


def test_map_shadow_without_encoder_is_fail_open(repo, tmp_path, monkeypatch, capsys, tiny):
    base = _map(repo, capsys=capsys)

    def missing(name=M.ENCODER_NAME):
        raise M.EncoderUnavailable("sentence-transformers is not installed")

    monkeypatch.setattr(M, "sentence_transformer_embedder", missing)
    log = tmp_path / "m.jsonl"
    got = _map(repo, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert got[0] == base[0] and got[1] == base[1]
    assert "shadow classifier skipped" in got[2] and "live map is unchanged" in got[2]
    assert not log.exists()


def test_map_shadow_log_with_off_is_a_usage_error(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    code = cli.main(["map", "--for", "pkg/use.py", "--repo", str(repo), "--classifier-mode", "off",
                     "--shadow-log", str(tmp_path / "x.jsonl")])
    capsys.readouterr()
    assert code == 2


def test_map_shadow_reads_each_blob_at_most_once(repo, tmp_path, monkeypatch, capsys, tiny):
    import collections
    from rco.core import gitread
    reads: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        reads.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    log = tmp_path / "m.jsonl"
    _map(repo, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert log.is_file()
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, twice
    reads.clear()
    cli.main(["map", "--for", "add two numbers", "--repo", str(repo), "--classifier-mode", "shadow",
              "--shadow-log", str(log)])
    capsys.readouterr()
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, twice


def test_encoder_load_draws_no_progress_bar_on_stderr(monkeypatch, capsys):
    import os
    import sys
    import types

    monkeypatch.delenv("TQDM_DISABLE", raising=False)
    monkeypatch.delenv("HF_HUB_DISABLE_PROGRESS_BARS", raising=False)
    fake = types.ModuleType("sentence_transformers")

    class SentenceTransformer:
        def __init__(self, *args, **kwargs):
            # stands in for the transformers "Loading weights" tqdm bar
            if os.environ.get("TQDM_DISABLE") != "1":
                sys.stderr.write("Loading weights: 0%\n")

    fake.SentenceTransformer = SentenceTransformer
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    monkeypatch.setattr(M, "_ENCODER", {})
    M.sentence_transformer_embedder("some/encoder")
    assert "Loading weights" not in capsys.readouterr().err
