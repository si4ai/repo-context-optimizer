"""rco map --search applies the resolved [filters] threshold to its hits (0.4.3)."""
from __future__ import annotations

import json

from rco import cli
from rco.core import fixture
from rco.core.output import Exit

FILES = {
    "pkg/config.py": "def config_load():\n    pass\n\ndef load_config_file():\n    pass\n\ndef unrelated():\n    pass\n",
    "pkg/configuration_helpers.py": "def helper():\n    pass\n",
}


def _names(capsys, repo, *extra):
    assert cli.main(["map", "--repo", str(repo), "--search", "config", *extra]) == Exit.OK
    return [n["name"] for n in json.loads(capsys.readouterr().out)]


def test_map_search_precision_filters_weaker_hits_and_recall_keeps_them(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", FILES)
    plain = _names(capsys, repo)
    recall = _names(capsys, repo, "--filter-preset", "recall")
    balanced = _names(capsys, repo, "--filter-preset", "balanced")
    precision = _names(capsys, repo, "--filter-preset", "precision")
    # default recall (0.30) keeps every regex hit, including module-only hits
    assert recall == plain
    assert "unrelated" in plain and "config_load" in plain
    # balanced (0.50) drops hits that match only through their module
    assert "unrelated" not in balanced and "config_load" in balanced
    # precision (0.70) keeps only names the regex matches from their first character
    assert precision == ["config_load"]
    assert precision != recall


def test_map_search_threshold_and_class_threshold(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", FILES)
    assert _names(capsys, repo, "--threshold", "0.0") == _names(capsys, repo)
    assert _names(capsys, repo, "--threshold", "0.85") == []
    kept = _names(capsys, repo, "--class-threshold", "function=0.9")
    assert "config_load" not in kept and "pkg.config" in kept


def test_map_search_reads_rco_toml_filters(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", {**FILES, "rco.toml": '[filters]\npreset = "precision"\n'})
    assert _names(capsys, repo) == ["config_load"]
    assert "unrelated" in _names(capsys, repo, "--filter-preset", "recall")


def test_map_search_with_docs_applies_filters(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", FILES)
    assert cli.main(["map", "--repo", str(repo), "--search", "config", "--docs", "--filter-preset", "precision"]) == Exit.OK
    out = json.loads(capsys.readouterr().out)
    nodes = out["nodes"] if isinstance(out, dict) and "nodes" in out else out
    assert [n["name"] for n in nodes] == ["config_load"]
