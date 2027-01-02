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
    assert set(CFG["fold"]["jobs"]) == {"readme_ledger", "pytest_full", "pytest_windows"}
    assert CFG["fold"]["base"] == "main" and CFG["fold"]["head_prefix"] == "release/"
    for name in ("readme_ledger", "pytest_full"):
        assert f"'{name}'" in JOBS[name]["if"]
        assert name not in CFG.get("always", []) and name not in CFG.get("flagged", [])


def test_ci_yml_has_no_spin_job():
    text = CI.read_text(encoding="utf-8")
    assert "\n  spin:\n" not in text
    assert "needs.select.outputs.spin" not in text


def test_spin_runs_in_the_shared_protocol_job():
    """Core runs rco conform on conformance.toml; the caller has no protocol job of its own."""
    manifest = tomllib.loads((ROOT / "conformance.toml").read_text(encoding="utf-8"))
    protocols = manifest["protocol"]
    assert "rco_update" in protocols
    for decl in protocols.values():
        assert decl["mode"] == "enforced"
        assert decl["backend"] == "spin"
        assert decl["model"] == "verify/spin/rco_update.pml"
        assert (ROOT / decl["model"]).is_file()
        assert decl["checks"]
        for path in [*decl["code"], *decl["tests"], *decl["concurrency_tests"], *decl["fault_tests"]]:
            assert (ROOT / path).is_file(), path
    assert "ci-core.yml@" in JOBS["core"]["uses"]
    for name in ("protocol_select", "protocol_conformance"):
        assert name not in JOBS
        assert name not in JOBS["ci_gate"]["needs"]
        assert name not in CFG["always"]
        assert name not in CFG.get("flag_events", {})
    judge = [s for s in JOBS["ci_gate"]["steps"] if s.get("name") == "judge caller gate"]
    assert len(judge) == 1 and judge[0]["run"] == "python3 .si4ai-github/tools/gate_plan.py judge --caller"


def test_config_tamper_is_path_selected():
    assert "config_tamper" in CFG["flagged"]
    assert "'config_tamper'" in JOBS["config_tamper"]["if"]
    # path selection now runs in the shared ci-core.yml select job
    assert "ci-core.yml@" in JOBS["core"]["uses"]
    assert "needs.core.outputs.plan" in JOBS["config_tamper"]["if"]


def test_the_gate_waits_for_every_validator_job():
    needs = JOBS["ci_gate"]["needs"]
    for name in ("core", "readme_ledger", "pytest_full", "config_tamper"):
        assert name in needs
