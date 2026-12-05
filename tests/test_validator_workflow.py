"""validator.yml: SPIN and the README ledger are fold-only."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "validator.yml"
CI = ROOT / ".github" / "workflows" / "ci.yml"

FOLD_IF = (
    "github.event_name == 'workflow_dispatch' || "
    "(github.event_name == 'pull_request' && "
    "github.base_ref == 'main' && "
    "startsWith(github.head_ref, 'release/'))"
)


def test_readme_ledger_is_fold_or_dispatch_only():
    text = WF.read_text(encoding="utf-8")
    assert "readme_ledger:" in text
    assert FOLD_IF in text
    # The workflow itself still starts on every pull request so
    # path-selected config_tamper can run; the ledger job must not.
    assert "workflow_dispatch:" in text


def test_ci_yml_has_no_spin_job():
    text = CI.read_text(encoding="utf-8")
    assert "\n  spin:\n" not in text
    assert "needs.select.outputs.spin" not in text
    assert "verify/spin/run.sh" not in text


def test_config_tamper_is_path_selected():
    text = WF.read_text(encoding="utf-8")
    assert "if: inputs.config_tamper" in text
    ci = CI.read_text(encoding="utf-8")
    assert "config_tamper: ${{ needs.select.outputs.config_tamper == 'true' }}" in ci
    assert "python ci/test_select.py --from-env" in ci


def test_full_pytest_is_fold_or_dispatch_only():
    text = WF.read_text(encoding="utf-8")
    assert "pytest_full:" in text
    assert FOLD_IF in text
