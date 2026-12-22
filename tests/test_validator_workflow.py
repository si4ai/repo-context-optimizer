"""The validator checks are jobs of ci.yml, planned by ci/gate.toml: SPIN and the
README ledger and the full suite on a fold only, config tamper when selected."""

import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
JOBS = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
CFG = tomllib.loads((ROOT / "ci" / "gate.toml").read_text(encoding="utf-8"))


def test_there_is_no_separate_validator_workflow():
    assert not (ROOT / ".github" / "workflows" / "validator.yml").exists()


def test_readme_ledger_and_full_pytest_are_fold_only():
    assert set(CFG["fold"]["jobs"]) == {"readme_ledger", "pytest_full", "pytest_windows", "pytest_macos"}
    assert CFG["fold"]["base"] == "main" and CFG["fold"]["head_prefix"] == "release/"
    for name in ("readme_ledger", "pytest_full"):
        assert f"'{name}'" in JOBS[name]["if"]
        assert name not in CFG.get("always", []) and name not in CFG.get("flagged", [])


def test_ci_yml_has_no_spin_job():
    text = CI.read_text(encoding="utf-8")
    assert "\n  spin:\n" not in text
    assert "needs.select.outputs.spin" not in text
    assert "verify/spin/run.sh" not in text


def test_config_tamper_is_path_selected():
    assert "config_tamper" in CFG["flagged"]
    assert "'config_tamper'" in JOBS["config_tamper"]["if"]
    assert "python ci/test_select.py --from-env" in CI.read_text(encoding="utf-8")


def test_the_gate_waits_for_every_validator_job():
    needs = JOBS["ci_gate"]["needs"]
    for name in ("readme_ledger", "pytest_full", "config_tamper", "pytest_macos"):
        assert name in needs
