"""ci_gate is the always-running merge gate in ci.yml."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
HYGIENE_GATE = ROOT / ".github" / "workflows" / "hygiene_gate.yml"
VALIDATOR = ROOT / ".github" / "workflows" / "validator.yml"
PR_TEXT = ROOT / ".github" / "workflows" / "pr_text.yml"

REQUIRED_NEEDS = (
    "select",
    "pytest",
    "package",
    "spin",
    "hidden_code_report",
    "hygiene_report",
    "role_trailer_report",
    "notice_report",
    "diff_affected_report",
    "update_store",
    "hygiene",
    "copy_matches_shared",
    "readme_ledger",
    "config_tamper",
    "pr_text",
)

PR_TEXT_PIN = re.compile(
    r"si4ai/\.github/\.github/workflows/pr_text\.yml@[0-9a-f]{40}"
)


def _jobs(text: str) -> dict[str, str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line == "jobs:")
    found: dict[str, str] = {}
    name = None
    buf: list[str] = []
    for line in lines[start + 1 :]:
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if m:
            if name is not None:
                found[name] = "\n".join(buf) + "\n"
            name = m.group(1)
            buf = [line]
            continue
        if name is not None:
            buf.append(line)
    if name is not None:
        found[name] = "\n".join(buf) + "\n"
    return found


def test_ci_gate_needs_every_pr_job_and_treats_skipped_as_ok():
    jobs = _jobs(CI.read_text(encoding="utf-8"))
    assert "ci_gate" in jobs
    body = jobs["ci_gate"]
    assert re.search(r"(?m)^\s+if: always\(\)\s*$", body)
    for job in REQUIRED_NEEDS:
        assert re.search(rf"(?m)^\s+- {job}\s*$", body), job
    assert "not in (\"success\", \"skipped\")" in body
    assert "sys.exit(1)" in body


def test_called_workflows_are_not_triggered_on_pull_request():
    for path in (HYGIENE_GATE, VALIDATOR):
        text = path.read_text(encoding="utf-8")
        assert "workflow_call:" in text
        assert re.search(r"(?m)^  pull_request:", text) is None
    pr_text = PR_TEXT.read_text(encoding="utf-8")
    assert re.search(r"(?m)^  pull_request:", pr_text) is None
    assert re.search(r"(?m)^  issues:", pr_text)


def test_ci_yml_calls_the_gate_jobs_and_matches_the_pr_text_pin():
    jobs = _jobs(CI.read_text(encoding="utf-8"))
    for name in ("hygiene", "copy_matches_shared"):
        assert "hygiene_gate.yml" in jobs[name]
        assert f"only: {name}" in jobs[name]
    for name in ("readme_ledger", "config_tamper"):
        assert "validator.yml" in jobs[name]
        assert f"only: {name}" in jobs[name]
    ci_pin = PR_TEXT_PIN.search(jobs["pr_text"])
    file_pin = PR_TEXT_PIN.search(PR_TEXT.read_text(encoding="utf-8"))
    assert ci_pin and file_pin and ci_pin.group(0) == file_pin.group(0)
