"""rco suspects shadow classifier: bundled v0004 model, opt-in --classifier-mode shadow."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco import cli  # noqa: E402
from rco.core import fixture  # noqa: E402
from rco.models import rco_suspects as M  # noqa: E402
from rco.models.rco_suspects import features as F  # noqa: E402
from rco.models.rco_suspects import shadow  # noqa: E402

EVAL = "def f(x):\n    return eval(x)\n"
FILES = {"app/a.py": EVAL, "README.md": "hello\n", "pyproject.toml": "[project]\nname = 'x'\n"}
REQUIRED = {"input_hash", "status_quo_decision", "classifier_pred", "confidence", "latency_ms"}
_ABS = re.compile(r"(^|[\"'\s])(/|[A-Za-z]:\\\\|~)")


def _repo(tmp_path: Path) -> Path:
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    return root


def _cli(root: Path, *args: str, capsys) -> tuple[int, str, str]:
    code = cli.main(["suspects", "--repo", str(root), "--json", *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_bundled_v0004_loads_with_no_absolute_paths():
    d = M.model_dir()
    names = sorted(p.name for p in d.iterdir())
    assert names == ["calibrator.json", "head.json", "manifest.json", "profiles.json",
                     "projection_finetune.json"]
    for p in d.iterdir():
        text = p.read_text(encoding="utf-8")
        assert text.isascii()
        assert "/workspace" not in text and "/home/" not in text
        for value in _strings(json.loads(text)):
            assert not value.startswith(("/", "~")) and "\\\\" not in value, (p.name, value)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["encoder_checkpoint"] == "projection_finetune.json"
    for name, want in manifest["files"].items():
        assert hashlib.sha256((d / name).read_bytes()).hexdigest() == want
    model = M.load_model()
    assert model.in_dims == 256 and len(model.projection) == 128
    assert d.name == M.MODEL_VERSION == "v0004"
    assert manifest["version"] == "v0004"
    assert not (d.parent / "v0001").exists()
    band = model.profiles["recall"]["default_band"]
    assert band["low"] == band["high"] == 0.2797465062857749
    assert set(model.profiles) == {"balanced", "precision", "recall"}


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_manifest_rejects_an_absolute_checkpoint(tmp_path):
    import shutil
    d = tmp_path / "m"
    shutil.copytree(M.model_dir(), d)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    manifest["encoder_checkpoint"] = "/" + "srv/encoder_ckpt/projection_finetune.json"
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(M.ModelError, match="relative path"):
        M.load_model(d)


def test_default_suspects_runs_shadow_and_matches_off(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    monkeypatch.delenv(shadow.ENV_MODE, raising=False)
    monkeypatch.delenv(shadow.ENV_LOG, raising=False)
    root = _repo(tmp_path)
    code, out, _ = _cli(root, capsys=capsys)
    code2, out2, _ = _cli(root, "--classifier-mode", "off", capsys=capsys)
    assert code == code2 == 0
    assert out == out2
    assert json.loads(out)["findings"]
    # Without .rco/ in repo, default shadow writes under the XDG cache dir (never dirties checkout)
    assert not (root / ".rco").exists()
    cache_log = tmp_path / "shadow" / "rco_suspects.jsonl"
    assert cache_log.is_file()
    assert len(cache_log.read_text(encoding="utf-8").splitlines()) == 1
    # Env opt-out skips shadow logging
    monkeypatch.setenv(shadow.ENV_MODE, "off")
    code3, out3, _ = _cli(root, capsys=capsys)
    assert code3 == 0 and out3 == out
    assert len(cache_log.read_text(encoding="utf-8").splitlines()) == 1


def test_shadow_mode_keeps_status_quo_output_and_writes_the_five_fields(tmp_path, capsys):
    root = _repo(tmp_path)
    _, base, _ = _cli(root, capsys=capsys)
    log = tmp_path / "shadow.jsonl"
    code, out, _ = _cli(root, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert code == 0
    assert out == base
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    row = rows[0]
    assert REQUIRED <= set(row)
    assert re.fullmatch(r"[0-9a-f]{64}", row["input_hash"])
    assert row["status_quo_decision"] == "flagged"
    assert row["classifier_pred"] in ("malicious", "benign", "undecided")
    assert 0.0 <= row["confidence"] <= 1.0
    assert row["latency_ms"] >= 0.0
    _cli(root, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_shadow_default_log_is_under_dot_rco(tmp_path, capsys):
    root = _repo(tmp_path)
    (root / ".rco").mkdir()
    _, base, _ = _cli(root, "--classifier-mode", "off", capsys=capsys)
    _, out, _ = _cli(root, "--classifier-mode", "shadow", capsys=capsys)
    assert out == base
    assert (root / shadow.DEFAULT_LOG).is_file()


def test_shadow_log_with_off_mode_is_a_usage_error(tmp_path, capsys):
    root = _repo(tmp_path)
    code, _, err = _cli(root, "--classifier-mode", "off", "--shadow-log", str(tmp_path / "x.jsonl"), capsys=capsys)
    assert code == 2
    assert "--shadow-log needs --classifier-mode shadow" in err


def test_shadow_works_without_hybrid_classifier(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "hybrid_classifier", None)
    root = _repo(tmp_path)
    log = tmp_path / "s.jsonl"
    code, _, err = _cli(root, "--classifier-mode", "shadow", "--shadow-log", str(log), capsys=capsys)
    assert code == 0
    assert "skipped" not in err
    assert log.is_file()
    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src/rco/models").rglob("*.py"))
    assert "import hybrid_classifier" not in src and "import_module(\"hybrid_classifier" not in src


def test_shadow_failure_leaves_the_report_unchanged(tmp_path, capsys, monkeypatch):
    root = _repo(tmp_path)
    _, base, _ = _cli(root, capsys=capsys)

    def broken(*a, **k):
        raise M.ModelError("bundled rco_suspects model is missing head.json")

    monkeypatch.setattr(M, "load_model", broken)
    code, out, err = _cli(root, "--classifier-mode", "shadow", "--shadow-log", str(tmp_path / "s.jsonl"),
                          capsys=capsys)
    assert code == 0
    assert out == base
    assert "shadow classifier skipped" in err and "rule-based report is unchanged" in err


def test_features_are_numbers_and_ecosystem_comes_from_manifests():
    row = F.sample_features([("pyproject.toml", b"[project]\n"), ("a.py", b"x = 1\n")])
    assert all(isinstance(v, (int, float)) for v in row.values())
    assert row["eco_pypi"] == 1 and row["eco_other"] == 0
    assert row["slice_files"] == row["flagged_files"]
    assert F.ecosystem_of(["pkg/package.json"]) == "npm"
    assert F.ecosystem_of(["notes.txt"]) == "other"


def test_help_documents_shadow_mode():
    import os
    import subprocess
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    proc = subprocess.run([sys.executable, "-m", "rco", "suspects", "--help"], capture_output=True,
                          text=True, env=env, check=False)
    assert proc.returncode == 0
    text = " ".join(proc.stdout.split())
    assert "--classifier-mode {off,shadow}" in text
    assert "--shadow-log" in text
    assert "recall profile" in text
