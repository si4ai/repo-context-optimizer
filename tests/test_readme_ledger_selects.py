"""R20: path-map jobs match select outputs, minus main-only jobs."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "readme_ledger", ROOT / "verify" / "validator" / "readme_ledger.py"
)
rl = importlib.util.module_from_spec(_spec)
sys.modules["readme_ledger"] = rl
_spec.loader.exec_module(rl)


def test_pytest_windows_is_main_only_not_path_mapped():
    assert "pytest_windows" in rl.MAIN_ONLY_SELECT_JOBS
    assert "pytest_windows" not in rl._map_jobs(ROOT)
    assert "pytest_windows" in rl._select_outputs(ROOT)


def test_path_map_matches_select_outputs_minus_main_only():
    toml_jobs = rl._map_jobs(ROOT)
    select_outputs = rl._select_outputs(ROOT)
    assert rl._select_gap(toml_jobs, select_outputs) == ""
    assert toml_jobs == select_outputs - rl.MAIN_ONLY_SELECT_JOBS


def test_select_gap_flags_a_main_only_job_in_the_path_map():
    toml_jobs = rl._map_jobs(ROOT) | {"pytest_windows"}
    select_outputs = rl._select_outputs(ROOT)
    gap = rl._select_gap(toml_jobs, select_outputs)
    assert "must not be path-mapped" in gap
    assert "pytest_windows" in gap


def test_select_gap_flags_a_missing_main_only_output():
    toml_jobs = rl._map_jobs(ROOT)
    select_outputs = rl._select_outputs(ROOT) - {"pytest_windows"}
    gap = rl._select_gap(toml_jobs, select_outputs)
    assert "missing main-only jobs" in gap
    assert "pytest_windows" in gap


def test_ci_green_and_selects_offline_is_untestable_not_fail():
    rl.CTX.update({"offline": True, "check_runs": False})
    status, detail = rl.ci_green_and_selects(ROOT)
    assert status == "UNTESTABLE"
    assert "offline" in detail
