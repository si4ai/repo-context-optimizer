"""filter presets, rco.toml [filters]/[concepts] parsing, and CLI precedence."""
from __future__ import annotations

import pytest

from rco import cli
from rco.core import config, filters, fixture
from rco.core.output import Exit, UsageError


def test_default_preset_is_recall_with_tradeoff_rationale():
    cfg = filters.FilterConfig()
    assert cfg.preset == "recall"
    assert cfg.base_threshold() == 0.30
    assert cfg.names_threshold_for() == 0.25
    assert cfg.model_threshold_for() == 0.35
    assert cfg.preset_spec.preferred_error == "false_positive"
    assert "false positives" in cfg.preset_spec.rationale

    bal = filters.FilterConfig(preset="balanced")
    assert bal.base_threshold() == 0.50
    assert bal.preset_spec.preferred_error == "equal"

    prec = filters.FilterConfig(preset="precision")
    assert prec.base_threshold() == 0.70
    assert prec.preset_spec.preferred_error == "false_negative"


def test_should_keep_and_per_class_overrides():
    cfg = filters.FilterConfig(preset="recall", overrides={"cs.ml": 0.65, "xcut.authn": 0.20})
    assert cfg.should_keep(0.30) is True
    assert cfg.should_keep(0.29) is False
    assert cfg.should_keep(0.60, "cs.ml") is False
    assert cfg.should_keep(0.65, "cs.ml") is True
    assert cfg.should_keep(0.20, "xcut.authn") is True


def test_cli_override_precedence():
    cfg = filters.FilterConfig(
        preset="precision",
        threshold=0.75,
        overrides={"cs.ml": 0.60, "net.http": 0.55},
    )
    # 1. No CLI flags -> rco.toml per-class > rco.toml threshold > rco.toml preset
    r0 = cfg.resolve()
    assert r0.threshold_for("cs.ml") == 0.60
    assert r0.threshold_for("other") == 0.75

    # 2. CLI preset overrides rco.toml preset and global threshold; rco.toml per-class stays
    r1 = cfg.resolve(cli_preset="recall")
    assert r1.preset == "recall"
    assert r1.threshold_for("other") == 0.30
    assert r1.threshold_for("cs.ml") == 0.60

    # 3. CLI global threshold overrides CLI preset and rco.toml per-class
    r2 = cfg.resolve(cli_preset="recall", cli_threshold=0.42)
    assert r2.threshold_for("other") == 0.42
    assert r2.threshold_for("cs.ml") == 0.42

    # 4. CLI per-class override has highest precedence
    r3 = cfg.resolve(cli_preset="precision", cli_threshold=0.42, cli_overrides={"cs.ml": 0.15})
    assert r3.threshold_for("cs.ml") == 0.15
    assert r3.threshold_for("other") == 0.42


def test_parse_class_thresholds_and_validation_errors():
    parsed = filters.parse_class_thresholds(["cs.ml=0.45", "net.http=0.2", "cs.ml=0.5"])
    assert parsed == {"cs.ml": 0.5, "net.http": 0.2}
    for bad in ("noequals", "=0.5", "a=abc", "a=-0.1", "a=1.5"):
        with pytest.raises(UsageError):
            filters.parse_class_threshold(bad)
    with pytest.raises(UsageError):
        filters.validate_preset("unknown", "test")
    with pytest.raises(UsageError):
        filters.validate_threshold(True, "test")


def test_rco_toml_filters_and_concepts_inheritance():
    toml_text = """
[filters]
preset = "balanced"
threshold = 0.48
[filters.thresholds]
"xcut.authn" = 0.25
"cs.ml" = 0.60

[concepts]
preset = "recall"
[concepts.thresholds]
"cs.ml" = 0.40
"""
    c = config.parse(toml_text)
    assert c.filters.preset == "balanced"
    assert c.filters.threshold_for("other") == 0.48
    assert c.filters.threshold_for("xcut.authn") == 0.25
    assert c.filters.threshold_for("cs.ml") == 0.60

    # [concepts] inherits [filters.thresholds], overrides preset & cs.ml, clears [filters] global threshold
    assert c.concepts.preset == "recall"
    assert c.concepts.threshold_for("other") == 0.30
    assert c.concepts.threshold_for("xcut.authn") == 0.25
    assert c.concepts.threshold_for("cs.ml") == 0.40

    # Without [concepts], concepts mirrors [filters]
    c2 = config.parse('[filters]\npreset = "precision"\n')
    assert c2.concepts == c2.filters
    assert c2.concepts.preset == "precision"


def test_rco_toml_filters_invalid_values_raise_usage_error():
    bad_docs = (
        "filters = 123\n",
        '[filters]\npreset = "fast"\n',
        "[filters]\nthreshold = true\n",
        "[filters]\nthreshold = 1.2\n",
        "[filters]\nthresholds = [0.5]\n",
        '[filters.thresholds]\n"a" = -0.1\n',
        '[concepts]\npreset = "nope"\n',
    )
    for doc in bad_docs:
        with pytest.raises(UsageError):
            config.parse(doc)


def test_map_cli_help_and_filter_flags(tmp_path, capsys):
    assert cli.main(["map", "--help"]) == 0
    help_out = capsys.readouterr().out
    assert "--filter-preset" in help_out
    assert "recall" in help_out and "precision" in help_out
    assert "false positives" in help_out

    repo, _ = fixture.make_repo(tmp_path / "r", {"pkg/a.py": '"""A."""\ndef f():\n    pass\n'})
    assert cli.main(["map", "--repo", str(repo), "--filter-preset", "recall", "--class-threshold", "cs.ml=0.4"]) == Exit.OK
    capsys.readouterr()
    assert cli.main(["map", "--repo", str(repo), "--threshold", "1.5"]) == Exit.USAGE
    assert "must be in [0.0, 1.0]" in capsys.readouterr().err
