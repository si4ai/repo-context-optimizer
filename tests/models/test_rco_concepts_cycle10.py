"""rco map --for shadow mode: bundled cycle 10 CPU blend (v0002)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rco import cli
from rco.concepts.items import items_from_paths
from rco.concepts.signals import RcoSignalAdapter
from rco.core import fixture
from rco.models import rco_concepts as M
from rco.models.rco_concepts import cycle10, shadow

BUNDLED = Path(M.__file__).parent / "v0002"
SRC = Path(M.__file__).resolve().parents[3]
PARITY = Path(__file__).resolve().parents[1] / "fixtures" / "rco_concepts_cycle10.json"
FILES = {
    "pkg/__init__.py": "",
    "pkg/core.py": "import sqlite3\n\n\ndef read_cache(conn):\n    return conn.execute('select 1')\n",
    "pkg/use.py": "from pkg.core import read_cache\n\n\ndef run(conn):\n    return read_cache(conn)\n",
    "pkg/http_api.py": "import urllib.request\n\n\ndef fetch(url):\n    return urllib.request.urlopen(url)\n",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (shadow.ENV_MODE, shadow.ENV_MODEL, shadow.ENV_LOG):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="module")
def model():
    return cycle10.load_model()


@pytest.fixture
def repo(tmp_path):
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    return Path(root)


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _run(repo: Path, query: str, *extra: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "rco", "map", "--for", query, "--repo", str(repo), *extra],
        capture_output=True, env=env, check=False,
    )


def _call(repo: Path, capsys, *extra: str):
    code = cli.main(["map", "--for", "pkg/use.py", "--repo", str(repo), *extra])
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_bundled_model_matches_manifest_and_reference_scores(model):
    manifest = json.loads((BUNDLED / "manifest.json").read_text(encoding="utf-8"))
    for name, want in manifest["files"].items():
        assert hashlib.sha256((BUNDLED / name).read_bytes()).hexdigest() == want
    assert model.version == "v0002" and model.cycle_id == "cycle_10"
    assert len(model.labels) == 56
    assert model.band == (0.30, 0.35, "accept")
    assert model.data["allow_judge"] is False and model.data["shadow_only"] is True
    assert sorted(p.name for p in BUNDLED.iterdir()) == ["head.json", "manifest.json", "profiles.json"]
    for case in json.loads(PARITY.read_text(encoding="utf-8"))["cases"]:
        got = cycle10.score_one(model, case["text"], case["metadata"])
        assert len(case["scores"]) == len(model.labels)
        for label, want in zip(model.labels, case["scores"]):
            assert got.scores[label] == pytest.approx(want, abs=1e-12)
        assert list(got.accepted) == sorted(
            label for label, want in zip(model.labels, case["scores"]) if want >= 0.30)
        assert list(got.gray) == sorted(
            label for label, want in zip(model.labels, case["scores"]) if 0.30 <= want <= 0.35)


def test_shadow_logs_query_and_files_with_extracted_signals(repo, tmp_path, monkeypatch, capsys, model):
    for name in ("sentence_transformers", "numpy", "sklearn", "hybrid_classifier"):
        monkeypatch.setitem(sys.modules, name, None)
    log = tmp_path / "shadow.jsonl"
    got = _call(repo, capsys, "--classifier-mode", "shadow", "--shadow-log", str(log))
    assert "shadow classifier skipped" not in got[2]
    rows = _rows(log)
    assert rows[0]["kind"] == "query" and rows[0]["query"] == "pkg/use.py"
    files = [r for r in rows if r["kind"] == "file"]
    assert {r["path"] for r in files} >= {"pkg/use.py", "pkg/core.py"}

    adapter = RcoSignalAdapter({p: t.encode("utf-8") for p, t in FILES.items()}, paths=sorted(FILES))
    items = {it.id: it for it in items_from_paths(sorted(FILES))}
    for row in rows:
        assert set(shadow.FIELDS) <= set(row)
        assert row["model"] == "rco_concepts/v0002"
        assert row["cycle_id"] == "cycle_10"
        if row["kind"] == "query":
            text, metadata, key = "pkg/use.py", None, "map-for:pkg/use.py"
        else:
            item = items[row["path"]]
            text = adapter.to_text(item)
            metadata = {"kind": "file", "signals": adapter.extract_signals([item])[0]}
            key = "map-file:" + row["path"]
        expected = cycle10.score_one(model, text, metadata)
        assert row["input_hash"] == shadow.input_hash(key, text)
        assert row["classifier_pred"] == list(expected.accepted)
        assert row["gray_labels"] == list(expected.gray)
    for row in files:
        assert row["overlap"] == sorted(set(rows[0]["classifier_pred"]) & set(row["classifier_pred"]))


def test_default_on_opt_out_and_unconfigured_environment(repo, tmp_path, monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        raise AssertionError("shadow scoring ran while disabled")

    with monkeypatch.context() as m:
        for name in (shadow.ENV_MODE, shadow.ENV_MODEL, shadow.ENV_LOG):
            m.delenv(name, raising=False)
        m.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
        base = _call(repo, capsys, "--classifier-mode", "off")
        # Default is shadow ON and writes to XDG cache when .rco/ is absent
        got_default = _call(repo, capsys)
        assert got_default[:2] == base[:2]
        assert not (repo / shadow.DEFAULT_LOG).exists()
        cache_log = tmp_path / "shadow" / "rco_concepts.jsonl"
        assert cache_log.is_file()
        assert _rows(cache_log)[0]["model"] == "rco_concepts/v0002"
        # opt-out via CLI flag or env var prevents shadow scoring
        m.setattr(cycle10, "load_map_model", unexpected)
        assert _call(repo, capsys, "--classifier-mode", "off") == base
        m.setenv(shadow.ENV_MODE, "off")
        assert _call(repo, capsys) == base

    # An explicitly empty model override is unconfigured: use the bundled model.
    monkeypatch.setenv(shadow.ENV_MODE, "shadow")
    monkeypatch.setenv(shadow.ENV_MODEL, "")
    log = tmp_path / "env.jsonl"
    monkeypatch.setenv(shadow.ENV_LOG, str(log))
    got = _call(repo, capsys)
    assert got[:2] == base[:2]
    assert _rows(log)[0]["model"] == "rco_concepts/v0002"


@pytest.mark.parametrize("query", ["pkg/use.py", "read cached database rows"])
@pytest.mark.parametrize("fmt", ["markdown", "json"])
def test_shadow_preserves_output_ranking_and_exit_status(repo, tmp_path, query, fmt):
    # Warm any cache the first command writes, then compare two actual processes.
    _run(repo, query, "--format", fmt)
    off = _run(repo, query, "--format", fmt, "--classifier-mode", "off")
    log = tmp_path / "shadow.jsonl"
    on = _run(repo, query, "--format", fmt, "--classifier-mode", "shadow", "--shadow-log", str(log))
    assert off.stdout
    assert off.returncode == 0
    assert on.returncode == off.returncode
    assert on.stdout == off.stdout
    assert on.stderr == off.stderr
    rows = _rows(log)
    assert rows[0]["kind"] == "query"
    assert all(r["model"] == "rco_concepts/v0002" for r in rows)


@pytest.mark.parametrize("failure", [
    "missing_bundle", "missing_override", "missing_file", "corrupt", "checksum", "bad_shape", "unwritable_log",
])
def test_model_failure_leaves_map_unchanged(repo, tmp_path, monkeypatch, capsys, failure):
    base = _call(repo, capsys)
    d = tmp_path / "model"
    log = tmp_path / "shadow.jsonl"
    if failure == "missing_bundle":
        monkeypatch.setattr(cycle10, "MODEL_VERSION", "absent")
    elif failure == "missing_override":
        monkeypatch.setenv(shadow.ENV_MODEL, str(d))
    elif failure == "unwritable_log":
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")
        log = blocker / "shadow.jsonl"
    else:
        shutil.copytree(BUNDLED, d)
        monkeypatch.setenv(shadow.ENV_MODEL, str(d))
        head = d / "head.json"
        if failure == "missing_file":
            head.unlink()
        elif failure == "corrupt":
            head.write_text("{", encoding="utf-8")
        elif failure == "checksum":
            with head.open("ab") as f:
                f.write(b" ")
        elif failure == "bad_shape":
            data = json.loads(head.read_text(encoding="utf-8"))
            data["models"] = []
            head.write_text(json.dumps(data), encoding="utf-8")
        if failure in ("corrupt", "bad_shape"):
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            man["files"]["head.json"] = hashlib.sha256(head.read_bytes()).hexdigest()
            (d / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    got = _call(repo, capsys, "--classifier-mode", "shadow", "--shadow-log", str(log))
    assert got[:2] == base[:2]
    assert "rco map: shadow classifier skipped" in got[2]
    assert "the live map is unchanged" in got[2]
    assert not log.exists()


def test_override_accepts_cycle10_bundle(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(shadow.ENV_MODEL, str(BUNDLED))
    log = tmp_path / "override.jsonl"
    _call(repo, capsys, "--classifier-mode", "shadow", "--shadow-log", str(log))
    assert {r["model"] for r in _rows(log)} == {"rco_concepts/v0002"}
